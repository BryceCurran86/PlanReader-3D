"""Fail-closed source-owner regression tests for repeated same-label rooms."""
from dataclasses import dataclass

import pytest

from pb_repeated_room_label_source_shadow import uniquely_owned_repeated_label_lines
from pb_same_view_room_area_authority import SameViewRoomAreaProducer
from test_same_view_room_area_authority_v1 import _source_and_rooms


@dataclass(frozen=True)
class NativeLine:
    observation_ids: tuple[str, ...]
    receipt_ids: tuple[str, ...]


A = NativeLine(("native-1", "native-2"), ("label-receipt-1",))
B = NativeLine(("native-3", "native-4"), ("label-receipt-2",))


def test_positive_unique_owners_are_order_invariant():
    owners = {
        "room-1": ("native-1", "native-2", "authority-1"),
        "room-2": ("native-3", "native-4", "authority-2"),
    }
    assert uniquely_owned_repeated_label_lines(owners, (A, B)) == {
        "room-1": A, "room-2": B,
    }
    assert uniquely_owned_repeated_label_lines(owners, (B, A)) == {
        "room-1": A, "room-2": B,
    }


@pytest.mark.parametrize("lines", [
    (A,), (A, B, B), (A, A),
    (A, NativeLine(("native-3",), ())),
    (A, NativeLine(("native-3", "unknown-word"), ("receipt",))),
    (A, NativeLine(("native-3", "native-3"), ("receipt",))),
])
def test_incomplete_duplicate_or_unowned_source_lines_abstain(lines):
    owners = {"room-1": ("native-1", "native-2"),
              "room-2": ("native-3", "native-4")}
    assert uniquely_owned_repeated_label_lines(owners, lines) == {}


def test_cross_room_shared_observation_abstains():
    owners = {
        "room-1": ("native-1", "native-2"),
        "room-2": ("native-1", "native-4"),
    }
    assert uniquely_owned_repeated_label_lines(owners, (A, B)) == {}


def test_invalid_native_observations_not_coerced():
    assert uniquely_owned_repeated_label_lines(
        {"room-1": ("native-1",), "room-2": (17,)}, (A, B)
    ) == {}
    assert uniquely_owned_repeated_label_lines(
        {"room-1": ("native-1", "native-1"), "room-2": ("native-3",)}, (A, B)
    ) == {}


def test_does_not_mutate_source_claims():
    owners = {"room-1": ["native-1", "native-2"],
              "room-2": ["native-3", "native-4"]}
    lines = [A, B]
    assert uniquely_owned_repeated_label_lines(owners, lines)
    assert lines == [A, B]
    assert owners["room-1"] == ["native-1", "native-2"]


def test_repeated_label_shadow_also_abstains_without_two_distinct_native_lines():
    # Two independent claimed physical rooms but only ONE native label line:
    # the shadow flag cannot manufacture the missing original second label.
    source, rooms = _source_and_rooms(duplicate_label=True)
    producer = SameViewRoomAreaProducer.from_source(source=source, rooms=rooms)
    original = producer.publish()
    shadow = producer.publish(repeated_label_source_ownership_shadow=True)
    assert original.records == ()
    assert shadow.records == ()
    assert shadow.unresolved_first_failure_by_physical_room_id == {
        "physical-room-1": "same_view_repeated_label_source_observation_ambiguous",
        "physical-room-2": "same_view_repeated_label_source_observation_ambiguous",
    }
    assert producer.publish() == original


def test_shadow_must_be_opted_into_by_explicit_boolean():
    source, rooms = _source_and_rooms()
    producer = SameViewRoomAreaProducer.from_source(source=source, rooms=rooms)
    with pytest.raises(TypeError):
        producer.publish(repeated_label_source_ownership_shadow="true")


def test_independent_native_repeated_rooms_have_distinct_metric_owners():
    import fitz
    from dataclasses import replace
    from test_same_view_room_area_authority_v1 import _payload
    from pb_source_visibility_authority import SourceVisibilityProducer
    from pb_same_view_room_area_authority import _trusted_lines_for_page

    with fitz.open(stream=_payload(), filetype="pdf") as fixture, fitz.open() as doc:
        page = doc.new_page(width=800, height=300)
        page.show_pdf_page(fitz.Rect(0, 0, 400, 300), fixture, 0)
        page.show_pdf_page(fitz.Rect(400, 0, 800, 300), fixture, 0)
        payload = doc.tobytes()
    source = SourceVisibilityProducer(producer_method="repeated-owner-test", producer_version="1")
    published = source.ingest_native_pdf_bytes(document_id="repeated-owner", source_bytes=payload,
        source_locator="memory://repeated-owner.pdf", page_ids=("1",))
    lines = sorted(_trusted_lines_for_page(source, revision_id=published.revision.revision_id,
                   page_id="1", candidate_labels=("TEST ROOM",)), key=lambda line: line.bbox)
    assert len(lines) == 2
    _, composition = _source_and_rooms(duplicate_label=True)
    rooms = tuple(replace(room, document_id=published.revision.document_id,
        revision_id=published.revision.revision_id, source_sha256=published.revision.source_sha256,
        snapshot_id=published.snapshot.snapshot_id,
        polygon_pdf_pts=tuple((x+400*i, y) for x, y in room.polygon_pdf_pts),
        room_label_evidence_ids=line.observation_ids)
        for i, (room, line) in enumerate(zip(composition.rooms, lines)))
    producer = SameViewRoomAreaProducer.from_source(source=source, rooms=replace(composition, rooms=rooms))
    assert producer.publish().records == ()
    result = producer.publish(repeated_label_source_ownership_shadow=True)
    assert len(result.records) == 2
    assert all(record.area_evidence.normalized_value == 8.64 for record in result.records)
    assert len({record.horizontal_dimension_id for record in result.records}) == 2
    assert len({record.vertical_dimension_id for record in result.records}) == 2
    assert not result.unresolved_physical_room_ids
    bad = replace(rooms[1], room_label_evidence_ids=rooms[0].room_label_evidence_ids)
    disputed = SameViewRoomAreaProducer.from_source(source=source, rooms=replace(composition, rooms=(rooms[0], bad)))
    assert disputed.publish(repeated_label_source_ownership_shadow=True).records == ()


def test_both_live_metric_passes_enable_native_repeated_label_owner_gate():
    import ast
    import inspect
    import pb_live_physical_net_wall_integration as integration
    tree = ast.parse(inspect.getsource(integration._collect_live_physical_net_wall_claim))
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute) and node.func.attr == "publish"
             and isinstance(node.func.value, ast.Call)
             and isinstance(node.func.value.func, ast.Attribute)
             and isinstance(node.func.value.func.value, ast.Name)
             and node.func.value.func.value.id == "SameViewRoomAreaProducer"]
    assert len(calls) == 2
    assert all(any(kw.arg == "repeated_label_source_ownership_shadow"
                   and isinstance(kw.value, ast.Constant) and kw.value.value is True
                   for kw in call.keywords) for call in calls)
