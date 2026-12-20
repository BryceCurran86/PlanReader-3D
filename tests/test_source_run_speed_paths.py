"""A faster run must read the same evidence: every kept, batched or worker-read value equals the plain one, and any
change to what it was worked out from is noticed."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import time
from types import SimpleNamespace

import fitz
import pytest

import pb_live_append_only_opening_area_composition as replay
import pb_native_dimension_cap_evidence as caps
import pb_source_cross_view_floor_correspondence_shadow as registration
import pb_source_run_workers as workers
from pb_page_source_digest import page_source_digest
from pb_source_observation_authority import ObservationSelector
from pb_source_visibility_authority import SourceVisibilityProducer, _ChangeCountedReceipts


def _pdf(pages=3, shift=0.0, rotation=0):
    document = fitz.open()
    for number in range(pages):
        page = document.new_page(width=420.0, height=260.0)
        for step in range(6):
            page.draw_line((40 + shift, 40 + 20 * step), (300, 40 + 20 * step), width=1)
            page.draw_line((40 + 40 * step, 40), (40 + 40 * step, 140), width=1)
        page.insert_text((60, 200), f"FLOOR PLAN {number + 1}")
        page.insert_text((60, 220), "SCALE 1:100")
        page.set_rotation(rotation)
    data = document.tobytes(garbage=4, deflate=True)
    document.close()
    return data


def _published(data):
    source = SourceVisibilityProducer(producer_method="speed-path-test", producer_version="1")
    return source, source.ingest_native_pdf_bytes(
        document_id="speed-path-test", source_bytes=data, source_locator="memory://speed-path-test.pdf")


# --- one page, read once -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("rotation", [0, 90])
def test_page_digest_survives_reading_and_changes_with_the_page(rotation):
    data = _pdf(rotation=rotation)
    with fitz.open(stream=data, filetype="pdf") as document, fitz.open(stream=data, filetype="pdf") as again:
        first = page_source_digest(document[0])
        assert first is not None
        document[0].get_drawings()
        document[0].get_text("words")
        assert page_source_digest(document[0]) == first == page_source_digest(again[0])
        assert page_source_digest(document[1]) != first
        again[0].draw_line((10, 10), (20, 20))
        assert page_source_digest(again[0]) != first
        document[0].set_rotation(180)
        assert page_source_digest(document[0]) != first


def test_page_digest_abstains_when_something_is_drawn_from_outside_the_page_content():
    with fitz.open(stream=_pdf(), filetype="pdf") as document:
        document[0].add_rect_annot(fitz.Rect(10, 10, 30, 30))
        assert page_source_digest(document[0]) is None
        assert page_source_digest(object()) is None


# --- receipts ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("write", [
    lambda t: t.__setitem__("a", 2), lambda t: t.__delitem__("a"), lambda t: t.pop("a"), lambda t: t.popitem(),
    lambda t: t.clear(), lambda t: t.update(b=1), lambda t: t.setdefault("b", 1), lambda t: t.__ior__({"b": 1}),
])
def test_every_write_to_a_receipt_table_is_counted(write):
    table = _ChangeCountedReceipts({"a": 1})
    before = table.changes
    assert table["a"] == 1 and table.get("z") is None and len(table) == 1
    assert table.changes == before
    write(table)
    assert table.changes > before


def test_lines_proved_together_equal_the_lines_proved_one_by_one():
    source, published = _published(_pdf())
    authority = source.authority()
    together = authority.visible_observations_on_pages(published, ("1", "2", "3"))
    assert set(together) == set(published.visible_observation_ids)
    for observation_id, record in together.items():
        single = authority.resolve_visible(ObservationSelector(
            published.revision.document_id, published.revision.revision_id, published.revision.source_sha256,
            published.snapshot.snapshot_id, observation_id)).observation
        assert record == single


def test_a_replaced_line_is_noticed_after_its_page_was_already_proved():
    source, published = _published(_pdf())
    owner = source.authority()
    assert owner.visible_observations_on_pages(published, ("1",))
    receipts = source._visibility_receipts
    first, other = ((published.snapshot.snapshot_id, i) for i in published.visible_observation_ids[:2])
    true_parent = receipts[first]
    receipts[first] = receipts[other]
    assert owner.visible_observations_on_pages(published, ("1",)) is None
    receipts[first] = true_parent
    assert owner.visible_observations_on_pages(published, ("1",))
    records = source._producer._store.observations
    records[first[0], true_parent] = replace(records[first[0], true_parent], geometry=(1.0, 2.0, 3.0, 4.0))
    assert owner.visible_observations_on_pages(published, ("1",)) is None
    assert owner.visible_observations_on_pages(object(), ("1",)) is None


# --- worker processes --------------------------------------------------------------------------------------------

def test_workers_read_what_the_run_reads_and_only_from_the_same_bytes(tmp_path, monkeypatch):
    data = _pdf()
    path = tmp_path / "plan.pdf"
    path.write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    with workers.source_run_workers(path, workers=0) as none:
        assert none is None
        _source, alone = _published(data)
    with workers.source_run_workers(path, workers=1) as active:
        active.read_pages((1, 2, 3), finish_text=False)
        _source, helped = _published(data)
        assert (helped.visible_observation_ids, helped.text_observation_ids, helped.coverage) == (
            alone.visible_observation_ids, alone.text_observation_ids, alone.coverage)
        assert active.take(("page", 9), ("decoded", sha, 9)) is workers.MISSING
        # A result counts only for exactly the arguments and the bytes it was asked for.
        target = f"{replay.__name__}:read_opening_replay"
        asked = {"page_id": "1", "producer_version": "1"}
        active.start_apart(target, **asked)
        assert workers.read_apart(target, "0" * 64, **asked) is workers.MISSING
        assert workers.read_apart(target, sha, **{**asked, "page_id": "2"}) is workers.MISSING
        assert workers.read_apart(target, sha, **asked) is workers.MISSING  # handed over, or refused, once
        active.start_apart(target, **asked)
        read = workers.read_apart(target, sha, **asked)
        assert [half["images"] for half in read] == [False, False]
        active.start_apart("pb_source_run_workers:no_such_step")
        assert workers.read_apart("pb_source_run_workers:no_such_step", sha) is workers.MISSING
        active.has_memory = lambda needs_kb: needs_kb < 10
        active.start_apart(target, needs_kb=10, **asked)
        active.start_apart(target, needs_kb=10, by_a_reader=True, **asked)
        active.start_waiting()
        assert workers.read_apart(target, sha, **asked) is workers.MISSING
        active.start_waiting()  # the run has taken that step itself: nothing is waiting any more
        assert workers.read_apart(target, sha, **asked) is workers.MISSING
        # A step that had to wait starts once there is memory, and its process ends with it.
        active.start_apart(target, needs_kb=10, **asked)
        active.has_memory = lambda _needs_kb: True
        active.start_waiting()
        assert [half["images"] for half in workers.read_apart(target, sha, **asked)] == [False, False]
        ends_by = time.monotonic() + 60
        while active._ending[-1].is_alive() and time.monotonic() < ends_by:  # its pool is collecting it as well
            time.sleep(0.05)
        assert not active._ending[-1].is_alive()
    assert workers.active_workers() is None


def test_a_worker_that_opened_other_bytes_gives_nothing(tmp_path):
    path = tmp_path / "plan.pdf"
    path.write_bytes(_pdf())
    with workers.source_run_workers(path, workers=1) as active:
        path.write_bytes(_pdf(shift=5.0))
        active.read_pages((1,), finish_text=False)
        assert active.take(("page", 1), ("decoded", active.source_sha256, 1)) is workers.MISSING


def test_another_reading_leaves_a_guarded_run_the_memory_it_must_keep_free(monkeypatch):
    import tools.four_job_windows_launcher as launcher
    import tools.run_source_closed_project_handoff as handoff

    monkeypatch.setattr(launcher, "sample_memory_kb", lambda _pid: (1, 1, 5_000_000))
    monkeypatch.delenv("PB_RUN_MIN_FREE_COMMIT_MB", raising=False)
    assert handoff._memory_for_another_reading(5_000_000)
    assert not handoff._memory_for_another_reading(5_000_001)
    monkeypatch.setenv("PB_RUN_MIN_FREE_COMMIT_MB", "3072")
    room = 5_000_000 - 3072 * 1024 - handoff._GROWTH_KB
    assert handoff._memory_for_another_reading(room)
    assert not handoff._memory_for_another_reading(room + 1)
    monkeypatch.setattr(launcher, "sample_memory_kb", lambda _pid: (0, 0, None))
    assert not handoff._memory_for_another_reading(0)


def test_an_opening_read_apart_can_never_add_an_area(monkeypatch):
    """A new area id sends the replay back into the run; it is not published from the worker's plain results."""
    digest = hashlib.sha256(b"pdf").hexdigest()
    baseline = SimpleNamespace(
        canonical_openings=(SimpleNamespace(source_sha256=digest, host_wall_id="w"),),
        opening_quantity_evidence=(SimpleNamespace(quantity_id="known"),))

    class RunHere(Exception):
        pass

    def read_here(*_args, **_kwargs):
        raise RunHere

    monkeypatch.setattr(replay, "_read_replay_page", read_here)
    read = {"images": True, "openings": (), "quantities": (SimpleNamespace(quantity_id="new"),),
            "timings": {"ingest_s": 0.0}}
    with pytest.raises(RunHere):
        replay.recover_source_opening_areas(
            baseline, b"pdf", page_id="1", producer_version="1", _read_apart=(read, read))
    with pytest.raises(RunHere):  # no worker result at all
        replay.recover_source_opening_areas(
            baseline, b"pdf", page_id="1", producer_version="1", _read_apart=(None, None))
    known = {**read, "quantities": (SimpleNamespace(quantity_id="known"),)}
    monkeypatch.setattr(replay, "_append_reproved_areas", lambda *a, **k: SimpleNamespace(canonical_openings=()))
    with pytest.raises(replay.SourceClosedRunConflictError):
        replay.recover_source_opening_areas(
            baseline, b"pdf", page_id="1", producer_version="1", _read_apart=(known, known))


# --- answers kept under their exact inputs -----------------------------------------------------------------------

def test_dimension_facts_are_compiled_again_when_any_input_differs(monkeypatch):
    calls = []
    monkeypatch.setattr(caps, "_compile_native_dimension_cap_components",
                        lambda **kwargs: calls.append(kwargs) or (len(calls),))
    caps._COMPILED.clear()
    lines = {"a": (0.0, 0.0, 10.0, 0.0), "b": (0.0, 0.0, 0.0, 5.0)}
    words = [{"id": "w", "text": "900", "bbox": (1.0, 1.0, 2.0, 2.0), "axis": (1.0, 0.0)}]
    try:
        first = caps.compile_native_dimension_cap_components(segments=lines, words=words)
        assert caps.compile_native_dimension_cap_components(segments=dict(lines), words=[dict(words[0])]) == first
        assert len(calls) == 1
        for changed in (
            dict(segments={**lines, "a": (0.0, 0.0, 10.000001, 0.0)}, words=words),
            dict(segments=dict(reversed(lines.items())), words=words),
            dict(segments=lines, words=[{**words[0], "text": "901"}]),
            dict(segments=lines, words=words, include_spans=True),
            dict(segments=lines, words=words, feature_ids={"a"}),
        ):
            assert caps.compile_native_dimension_cap_components(**changed) != first
        seen = len(calls)
        for _ in range(2):  # an input that cannot be written down is never kept
            caps.compile_native_dimension_cap_components(segments=lines, words=[{**words[0], "extra": object()}])
        assert len(calls) == seen + 2
    finally:
        caps._COMPILED.clear()


def test_a_kept_sheet_registration_is_a_private_copy():
    sheet = {"H": {10.0: [(0.0, 100.0)], 50.0: [(0.0, 100.0)]}, "V": {0.0: [(10.0, 50.0)], 100.0: [(10.0, 50.0)]}}
    registration._RANKED_REGISTRATIONS.clear()
    first = registration.rank_registrations(sheet, sheet)
    assert len(registration._RANKED_REGISTRATIONS) == 1
    expected = registration._rank_registrations(
        sheet, sheet, orientations=registration.D4, identity_scales=(0.5, 0.75, 1.0, 1.25, 2.0), topn=30,
        tol=registration.COORD_TOL, identity_only=False)
    assert first == expected
    first.append({"forged": True})
    for row in first:
        row["forged"] = True
    assert registration.rank_registrations(sheet, sheet) == expected


# --- rooms compared with one wall inventory ----------------------------------------------------------------------

def _claim_of_one_square():
    page = dict(document_id="d", revision_id="r", source_sha256="s", snapshot_id="n", page_id="1")
    corners = ((0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0))
    walls = tuple(SimpleNamespace(
        canonical_wall_id=f"wall-{i}", member_wall_candidate_ids=(), role="internal_finished_wall_face",
        physical_identity_resolved=True, **page,
        plan_members=(SimpleNamespace(centerline_pts=(corners[i], corners[(i + 1) % 4])),)) for i in range(4))
    room = SimpleNamespace(
        canonical_room_id="room", canonical_bounding_wall_ids=(), bounding_wall_ids=(), bounding_wall_candidate_ids=(),
        wall_relationships_complete=False, polygon_pdf_pts=corners, **page)
    return SimpleNamespace(canonical_rooms=(room,), canonical_walls=walls, canonical_floors=(),
                           unresolved_wall_candidate_ids=(), candidate_to_canonical_wall_id=None)


def test_rooms_are_compared_with_the_walls_once_for_one_claim(monkeypatch):
    import pb_cursor_raster_source_recognition_runtime as runtime

    built = []
    inventory = runtime._CursorParentWallInventory
    monkeypatch.setattr(runtime, "_CursorParentWallInventory", lambda *a: built.append(a) or inventory(*a))
    claim = _claim_of_one_square()
    apply = runtime.cursor_apply_authenticated_parent_bounding_walls_to_claim
    assert apply(claim) is claim and apply(claim) is claim
    assert claim.canonical_rooms[0].canonical_bounding_wall_ids == ("wall-0", "wall-1", "wall-2", "wall-3")
    assert len(built) == 1
    # Another wall record on the same edge: the rooms are compared again, and the shared edge has no single owner.
    claim.canonical_walls += (SimpleNamespace(**{**vars(claim.canonical_walls[0]), "canonical_wall_id": "rival"}),)
    claim.canonical_rooms = (SimpleNamespace(**{
        **vars(claim.canonical_rooms[0]), "canonical_bounding_wall_ids": (), "bounding_wall_ids": (),
        "wall_relationships_complete": False}),)
    apply(claim)
    assert len(built) == 2
    assert claim.canonical_rooms[0].canonical_bounding_wall_ids == ()


def test_a_worker_never_runs_the_script_that_started_the_run(tmp_path, monkeypatch):
    """Under Streamlit ``__main__`` is the whole app, or a page that is gone."""
    import sys
    import types

    data = _pdf()
    path = tmp_path / "plan.pdf"
    path.write_bytes(data)
    script = tmp_path / "app.py"
    script.write_text(f"open({str(tmp_path / 'ran')!r}, 'w').close()\nraise SystemExit(3)\n")
    app = types.ModuleType("__main__")
    app.__file__ = str(script)
    monkeypatch.setitem(sys.modules, "__main__", app)
    target = f"{replay.__name__}:read_opening_replay"
    asked = {"page_id": "1", "producer_version": "1"}
    with workers.source_run_workers(path, workers=1) as active:
        active.start_apart(target, **asked)
        read = workers.read_apart(target, hashlib.sha256(data).hexdigest(), **asked)
    assert [half["images"] for half in read] == [False, False]
    assert not (tmp_path / "ran").exists()
