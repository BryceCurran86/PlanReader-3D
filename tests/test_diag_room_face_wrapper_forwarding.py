from types import SimpleNamespace

import pytest

from tools import diag_lot16_room_face_scope as diagnostic


def test_replay_wrapper_forwards_planarize_and_restores_original(monkeypatch, tmp_path):
    pdf = tmp_path / "source.pdf"
    pdf.write_bytes(b"fixture")
    monkeypatch.setattr(diagnostic, "_native_word_label_census", lambda *a, **k: ())
    planarize = object()
    outcome = SimpleNamespace(status="test", reason_codes=(), records=())
    calls = []

    def derive(scope, *, planarize):
        calls.append(planarize)
        return outcome

    monkeypatch.setattr(diagnostic.face_authority, "_derive_scope_outcome", derive)

    class StopAfterDerivation(Exception):
        pass

    def collect(*args, **kwargs):
        result = diagnostic.face_authority._derive_scope_outcome(
            SimpleNamespace(records=()), planarize=planarize)
        assert result is outcome
        raise StopAfterDerivation

    monkeypatch.setattr(diagnostic, "collect_live_physical_net_wall_claim", collect)
    with pytest.raises(StopAfterDerivation):
        diagnostic.inspect_source(pdf, 0)
    assert calls == [planarize]
    assert diagnostic.face_authority._derive_scope_outcome is derive
