"""Original source green-hatch exclusion works for any physical floor."""
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace
import os

import fitz

from pb_source_green_hatch_room_exclusion import (
    collect_native_green_hatch_exclusions,
    quarantine_ordinary_hatched_floor_quantities,
)
from tests.test_live_floor_finish_area_source_closed_export import _quantity


def _pdf(*, green=True, full=True):
    pdf = fitz.open()
    page = pdf.new_page(width=200, height=200)
    color = (0, .5, 0) if green else (0, 0, 1)
    for i in range(12 if full else 2):
        a = (43 + i * 7, 43 + i * 5)
        page.draw_line(a, (a[0] + 28, a[1] + 28), color=color, width=.7)
    data = pdf.tobytes()
    pdf.close()
    return data


def _floor(data, **kwargs):
    values = dict(page_id="1", source_sha256=sha256(data).hexdigest(),
                  canonical_floor_id="unseen-f1",
                  source_room_face_record_id="unseen-face-1",
                  physical_floor_surface_id="physical-floor-1",
                  polygon_pdf_pts=((30.,30.),(170.,30.),(170.,170.),(30.,170.)),
                  geometry_complete=True, physical_floor_surface_identity_resolved=True)
    values.update(kwargs)
    return SimpleNamespace(**values)


def test_source_native_parallel_hatch_crosses_unseen_physical_room():
    data = _pdf()
    (witness,) = collect_native_green_hatch_exclusions(data, (_floor(data),))
    assert witness.canonical_floor_id == "unseen-f1"
    assert witness.source_sha256 == sha256(data).hexdigest()
    assert len(witness.native_path_ids) >= 5
    assert not witness.commercial_quantity_allowed
    assert (witness,) == collect_native_green_hatch_exclusions(data, (_floor(data),))


def test_not_blue_not_two_green_strokes_not_false_source_or_missing_room():
    for source in (_pdf(green=False), _pdf(full=False)):
        assert collect_native_green_hatch_exclusions(source, (_floor(source),)) == ()
    data = _pdf()
    assert collect_native_green_hatch_exclusions(data, (_floor(data, source_sha256="a"*64),)) == ()
    assert collect_native_green_hatch_exclusions(data, (_floor(data, geometry_complete=False),)) == ()
    assert collect_native_green_hatch_exclusions(data, (_floor(data, page_id="99"),)) == ()
    floor = _floor(data)
    assert collect_native_green_hatch_exclusions(data, (floor, floor)) == ()


def test_hatched_floor_ordinary_finish_abstains_but_independent_specialty_survives():
    data = _pdf()
    (witness,) = collect_native_green_hatch_exclusions(data, (_floor(data),))
    original = _quantity()
    original = replace(original, input_entity_ids=(witness.canonical_floor_id,),
                       metadata={**dict(original.metadata),
                                 "source_sha256":witness.source_sha256})
    (excluded,) = quarantine_ordinary_hatched_floor_quantities((original,), (witness,))
    assert excluded.abstained and excluded.value is None
    assert excluded.metadata["inclusion_status"] == "EXCLUSION"
    assert witness.witness_id in excluded.evidence_ids
    assert original.value is not None and not original.abstained
    specialty = replace(original, metadata={
        **original.metadata, "specialty_finish_independent_source_authority":True,
        "specialty_finish_source_evidence_id":"original_schedule_specialty_finish",
    })
    (blocked_hint,) = quarantine_ordinary_hatched_floor_quantities((specialty,), (witness,))
    assert blocked_hint.abstained
    assert blocked_hint.metadata["commercial_projection_allowed"] is False
    # Independently issued specialty trade quantities use a distinct family.
    specialty_issuer = replace(specialty, family="specialty_epoxy_floor_area")
    assert quarantine_ordinary_hatched_floor_quantities(
        (specialty_issuer,), (witness,),
    ) == (specialty_issuer,)


def test_source_belongs_to_own_room_and_cannot_quarantine_a_different_room():
    data = _pdf()
    (witness,) = collect_native_green_hatch_exclusions(data, (_floor(data),))
    quantity = replace(_quantity(), input_entity_ids=("other-room",))
    assert quarantine_ordinary_hatched_floor_quantities((quantity,), (witness,)) == (quantity,)
    bad_sha = replace(quantity, input_entity_ids=(witness.canonical_floor_id,),
                      metadata={"source_sha256":"f"*64})
    assert quarantine_ordinary_hatched_floor_quantities((bad_sha,), (witness,)) == (bad_sha,)


def test_owner_uploaded_original_hatch_proof_if_provisioned():
    path = os.environ.get("PLANREADER_ORIGINAL_MARYBOROUGH")
    if not path:
        return
    data = open(path, "rb").read()
    assert sha256(data).hexdigest() == (
        "b1be53531412005f42937c89d0cfce66fbbe608315016bbb56731029ffc9e007"
    )
    # Source-positive viewport witness only, NOT a commercial floor polygon;
    # production source must supply the independently proven physical room.
    floor = _floor(
        data, page_id="7",
        polygon_pdf_pts=((350.,855.),(525.,855.),(525.,1080.),(350.,1080.)),
    )
    (witness,) = collect_native_green_hatch_exclusions(data, (floor,))
    assert len(witness.native_path_ids) >= 10


def test_source_owned_green_hatch_excludes_only_matching_ceiling_and_keeps_specialty():
    from pb_source_green_hatch_room_exclusion import (
        quarantine_ordinary_hatched_ceiling_quantities,
    )
    from tests.test_live_ceiling_lining_source_closed_export import _quantity as ceiling_quantity

    data = _pdf()
    floor = _floor(data)
    floor.room_entity_id = "independent-physical-room"
    floor.document_id = "unknown-document"
    floor.revision_id = "unknown-revision"
    (witness,) = collect_native_green_hatch_exclusions(data, (floor,))
    ceiling = SimpleNamespace(
        canonical_ceiling_id="canonical-ceiling-unknown",
        room_entity_id=floor.room_entity_id,
        source_sha256=witness.source_sha256,
        document_id=floor.document_id, revision_id=floor.revision_id,
        geometry_complete=True,
    )
    original = replace(
        ceiling_quantity(), input_entity_ids=(ceiling.canonical_ceiling_id,),
        metadata={"source_sha256": witness.source_sha256},
    )
    (excluded,) = quarantine_ordinary_hatched_ceiling_quantities(
        (original,), (ceiling,), (floor,), (witness,),
    )
    assert excluded.abstained and excluded.value is None
    assert excluded.metadata["inclusion_status"] == "EXCLUSION"
    assert witness.witness_id in excluded.evidence_ids
    foreign = SimpleNamespace(**{**vars(ceiling), "room_entity_id": "other-room"})
    assert quarantine_ordinary_hatched_ceiling_quantities(
        (original,), (foreign,), (floor,), (witness,)
    ) == (original,)
    specialty = replace(original, metadata={
        **original.metadata,
        "specialty_finish_independent_source_authority": True,
        "specialty_finish_source_evidence_id": "source-schedule-specialty",
    })
    (blocked_hint,) = quarantine_ordinary_hatched_ceiling_quantities(
        (specialty,), (ceiling,), (floor,), (witness,)
    )
    assert blocked_hint.abstained
    assert blocked_hint.metadata["commercial_projection_allowed"] is False
    dedicated = replace(specialty, family="specialty_insulated_ceiling_panel_area")
    assert quarantine_ordinary_hatched_ceiling_quantities(
        (dedicated,), (ceiling,), (floor,), (witness,)
    ) == (dedicated,)


def test_source_hatch_cannot_exclude_self_crossing_polygon():
    data = _pdf()
    bowtie = ((30., 30.), (170., 170.), (30., 170.), (170., 30.))
    assert collect_native_green_hatch_exclusions(
        data, (_floor(data, polygon_pdf_pts=bowtie),),
    ) == ()

def test_localized_green_hatch_does_not_exclude_whole_room():
    doc = fitz.open()
    page = doc.new_page(width=200,height=200)
    # Enough parallel paths and midpoint spread to pass the old rule,
    # but physically confined to a narrow region against one wall.
    for i in range(8):
        x=105+(i%4)*12
        y=40+i*12
        page.draw_line((x,y),(x+16,y+16),color=(0,.5,0),width=.5)
    data=doc.tobytes()
    doc.close()
    assert collect_native_green_hatch_exclusions(data,(_floor(data),))==()


def test_opposite_wall_fixture_hatch_does_not_exclude_whole_room():
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    # Two small hatched benches on opposite walls span >50% of the room's
    # bounding box in both axes, while leaving the room interior unhatched.
    for i in range(4):
        page.draw_line((35, 130 + i * 6), (51, 146 + i * 6), color=(0, .5, 0), width=.5)
        page.draw_line((145, 35 + i * 6), (161, 51 + i * 6), color=(0, .5, 0), width=.5)
    data = doc.tobytes()
    doc.close()
    assert collect_native_green_hatch_exclusions(data, (_floor(data),)) == ()


def test_original_room_wide_and_local_green_hatch_distinguished():
    path=os.environ.get("PLANREADER_ORIGINAL_MARYBOROUGH")
    if not path:
        return
    data=open(path,"rb").read()
    office=_floor(data,page_id="7",
        polygon_pdf_pts=((173.04,1382.72),(316.8,1382.72),(316.8,1585.04),(173.04,1585.04)))
    cold=_floor(data,page_id="7",canonical_floor_id="cold",source_room_face_record_id="cold-face",
        physical_floor_surface_id="cold-floor",
        polygon_pdf_pts=((350.,855.),(525.,855.),(525.,1080.),(350.,1080.)))
    assert [w.canonical_floor_id for w in collect_native_green_hatch_exclusions(data,(office,cold))]==["cold"]

def test_hatch_witness_requires_complete_distinct_physical_identity():
    data = _pdf()
    for field in ("canonical_floor_id", "source_room_face_record_id", "physical_floor_surface_id"):
        for bad in (None, "", " "):
            assert collect_native_green_hatch_exclusions(data, (_floor(data, **{field: bad}),)) == ()
    a = _floor(data)
    b = _floor(data, canonical_floor_id="another-floor", source_room_face_record_id="another-face")
    assert collect_native_green_hatch_exclusions(data, (a, b)) == ()


def test_hatch_ceiling_transfer_rejects_stale_face_page_and_ambiguous_floor():
    from pb_source_green_hatch_room_exclusion import quarantine_ordinary_hatched_ceiling_quantities
    from tests.test_live_ceiling_lining_source_closed_export import _quantity as ceiling_quantity
    data = _pdf()
    floor = _floor(data, room_entity_id="room", document_id="doc", revision_id="rev")
    (witness,) = collect_native_green_hatch_exclusions(data, (floor,))
    ceiling = SimpleNamespace(canonical_ceiling_id="ceiling", room_entity_id="room",
        document_id="doc", revision_id="rev", source_sha256=witness.source_sha256,
        geometry_complete=True)
    q = replace(ceiling_quantity(), input_entity_ids=("ceiling",),
                metadata={"source_sha256": witness.source_sha256})
    apply = quarantine_ordinary_hatched_ceiling_quantities
    assert apply((q,), (ceiling,), (floor,), (witness,))[0].abstained
    for changed in ({"source_room_face_record_id": "foreign-face"}, {"page_id": "2"},
                    {"revision_id": ""}, {"physical_floor_surface_identity_resolved": False}):
        stale = SimpleNamespace(**{**vars(floor), **changed})
        assert apply((q,), (ceiling,), (stale,), (witness,)) == (q,)
    assert apply((q,), (ceiling,), (floor,), (witness, witness)) == (q,)
    duplicate = SimpleNamespace(**{**vars(floor), "room_entity_id": "another-room"})
    assert apply((q,), (ceiling,), (duplicate, floor), (witness,)) == (q,)
