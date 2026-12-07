from dataclasses import replace
from hashlib import sha256
import os
from types import SimpleNamespace

import fitz
import pytest

from pb_owner_native_page_checkpoint import native_page_checkpoint_scope
from pb_source_closed_run_export import seal_source_closed_run
from pb_quantity_takeoff_adapter import quantities_to_takeoff_output_rows
from tests.test_customer_output_verification import quantity, trace, authority
from tools import run_source_closed_project_handoff as handoff

pytestmark = pytest.mark.skipif(os.name != 'posix', reason='private POSIX cache')


def test_verified_quantity_checkpoint_survives_interrupted_publication(tmp_path, monkeypatch):
    pdf = tmp_path / 'source.pdf'
    with fitz.open() as doc:
        doc.new_page()
        doc.save(pdf)
    digest = sha256(pdf.read_bytes()).hexdigest()
    q = quantity('qty-1', 'floor-1')
    q = replace(q, metadata={**q.metadata, 'source_sha256': digest}, status='firm')
    t = replace(trace(q), source_sha256=digest)
    sealed = seal_source_closed_run((q,), project_id='project-7', traces_by_quantity_id={q.quantity_id:t})
    rows = quantities_to_takeoff_output_rows((q,), traces_by_quantity_id={q.quantity_id:t},
                                           authorities_by_quantity_id={q.quantity_id:authority()})
    claim = SimpleNamespace(status=SimpleNamespace(value='corroborated'), reason_codes=(),
                           canonical_walls=(), canonical_openings=(), canonical_rooms=(),
                           canonical_floors=(), canonical_spaces=(), room_area_quantity_evidence=(),
                           floor_finish_quantity_evidence=(), opening_quantity_evidence=(),
                           opening_count_quantity_evidence=())
    monkeypatch.setattr(handoff, '_source_page_scopes', lambda path: ((0,), (), 1))
    monkeypatch.setattr(handoff, 'collect_live_physical_net_wall_claim', lambda *a, **k: claim)
    monkeypatch.setattr(handoff, 'publish_live_floor_area_quantities', lambda c: (q,))
    monkeypatch.setattr(handoff, 'seal_live_floor_area_run', lambda *a, **k: sealed)
    monkeypatch.setattr(handoff, 'project_live_floor_area_customer_rows', lambda *a, **k: rows)
    monkeypatch.setattr(handoff, 'collect_live_ceiling_lining_claims', lambda *a, **k: SimpleNamespace())
    monkeypatch.setattr(handoff, 'publish_live_ceiling_area_quantities', lambda c: ())
    kwargs = dict(pdf_path=pdf, project_id='project-7', workspace_id=7)
    cold = tmp_path / 'cold'
    cold_summary = handoff.generate_project_handoff(**kwargs, output_dir=cold)
    assert cold_summary['customer_rows_verified'] is True
    original_publish = handoff._publish_source_measurement_artifacts
    def interrupted(**kw):
        raise KeyboardInterrupt('simulated interruption before publication')
    cache = tmp_path / 'cache'
    with native_page_checkpoint_scope(cache, '1' * 40):
        with monkeypatch.context() as m:
            m.setattr(handoff, '_publish_source_measurement_artifacts', interrupted)
            with pytest.raises(KeyboardInterrupt):
                handoff.generate_project_handoff(**kwargs, output_dir=tmp_path / 'interrupted')
        assert len(list(cache.glob('*.quantity'))) == 1
        assert not (tmp_path / 'interrupted' / 'project-7.json').exists()
        def unavailable(*args, **kwargs):
            raise AssertionError('physical extraction must not repeat for a completed verified receipt')
        monkeypatch.setattr(handoff, 'collect_live_physical_net_wall_claim', unavailable)
        resumed = tmp_path / 'resumed'
        summary = handoff.generate_project_handoff(**kwargs, output_dir=resumed)
        assert summary['customer_rows_verified'] is True
        assert summary['benchmark_score_granted'] is False
        assert summary['combined_run_file'] == str(resumed / 'project-7.json')
        for path in ('project-7.json', 'verified_customer_rows.json', 'family_runs/floor_area.sealed.json'):
            assert (cold / path).read_bytes() == (resumed / path).read_bytes()
        # Changed controls select a different checkpoint, never old authority.
        with pytest.raises(AssertionError, match='physical extraction'):
            handoff.generate_project_handoff(**kwargs, output_dir=tmp_path / 'changed', viewport_wall_identity_links=False)
        for path in cache.glob('*.quantity'):
            path.write_bytes(b'corrupt')
        with pytest.raises(AssertionError, match='physical extraction'):
            handoff.generate_project_handoff(**kwargs, output_dir=tmp_path / 'tampered')
    with native_page_checkpoint_scope(cache, '2' * 40):
        with pytest.raises(AssertionError, match='physical extraction'):
            handoff.generate_project_handoff(**kwargs, output_dir=tmp_path / 'changed-app')
