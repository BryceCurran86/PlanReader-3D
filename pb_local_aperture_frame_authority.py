"""Original-source aperture frame proof, independent of whole-wall completeness.

Local closed solid flanks are structural evidence, not global W4 wall IDs.
This authority cannot grant a wall deduction or invent a vertical axis.
"""
from dataclasses import dataclass
import math
from pb_migration_contracts import EvidenceResolutionStatus as Status, stable_contract_id
from pb_source_observation_authority import ObservationSelector
from pb_physical_opening_authority import PhysicalOpeningAuthority
import pb_opening_host_binding_authority as host


@dataclass(frozen=True)
class LocalApertureFrame:
    record_id: str
    opening_id: str
    source_observation_ids: tuple
    origin_pt: tuple
    axis: tuple
    width_pt: float
    flanks: tuple
    partition_receipt_ids: tuple


def prove_local_aperture_frame(authority, selector, peers):
    if type(authority) is not PhysicalOpeningAuthority or type(selector) is not ObservationSelector:
        return None
    existence = authority.prove_existence(selector)
    record = existence.existence_record
    if existence.status is not Status.CORROBORATED or record is None:
        return None
    if record.structural_pattern not in host.RASTER_WALL_BAND_HOST_PATTERNS:
        return None
    geometry = host._opening_geometry(authority, record)
    if geometry is None:
        return None
    visibility = authority.source_visibility_authority()
    support = []
    for oid in record.source_observation_ids:
        proof = visibility.resolve_raster_opening_primitive(ObservationSelector(
            record.document_id, record.revision_id, record.source_sha256, record.snapshot_id, oid))
        obs = proof.observation
        if (proof.status is not Status.CORROBORATED or obs is None
                or obs.page_id != record.page_id or obs.observation_id != oid):
            return None
        support.append(obs)
    flanks = host._raster_source_band_flanks(support, geometry)
    if not flanks:
        return None
    # The jamb edges are the actual aperture limits. Different local face
    # offsets are retained, not averaged into a fictional uniform wall.
    left, right = flanks['left'], flanks['right']
    width = right[4] - left[4]
    if not math.isfinite(width) or width <= 0:
        return None
    if min(left[3], right[3]) <= max(left[2], right[2]):
        return None
    partitions = []
    for peer in peers:
        if peer == selector:
            continue
        other = authority.prove_existence(peer)
        rival = other.existence_record
        if other.status is not Status.CORROBORATED or rival is None:
            return None
        if rival.record_id == record.record_id or rival.page_id != record.page_id:
            continue
        if rival.viewport_id != record.viewport_id:
            continue
        # Shared piers are allowed only when the apertures themselves are
        # independently partitioned by the physical source authority.
        receipt = authority.partition_receipt(selector, peer)
        if not receipt.is_physically_distinct or not authority.verify_partition_receipt(receipt, selector, peer):
            return None
        partitions.append(receipt.receipt_id)
    payload = dict(opening_id=record.record_id, source_observation_ids=tuple(sorted(record.source_observation_ids)),
        origin_pt=tuple(geometry.origin[i]+left[4]*geometry.axis[i] for i in range(2)),
        axis=geometry.axis, width_pt=width, flanks=tuple(sorted(flanks.items())),
        partition_receipt_ids=tuple(sorted(set(partitions))))
    return LocalApertureFrame(stable_contract_id('local_aperture_frame', dict(payload, snapshot=record.snapshot_id), digest_chars=32), **payload)


def local_metric_axes(frame, *, mm_per_point, height_mm=None):
    """Calculate independent axes; no height inference from wall thickness."""
    if type(frame) is not LocalApertureFrame or type(mm_per_point) not in (int,float) or not math.isfinite(mm_per_point) or mm_per_point <= 0:
        return None, None, None
    width = frame.width_pt * mm_per_point / 1000
    height = height_mm / 1000 if type(height_mm) in (int,float) and math.isfinite(height_mm) and height_mm > 0 else None
    return width, height, width * height if height is not None else None


def local_figured_width_mm(label, opening_id, opening_kind):
    """Use an already source-owned printed width, without requiring scale."""
    from pb_opening_label_dimension_authority import OpeningLabelDimensionResult
    if type(label) is not OpeningLabelDimensionResult or label.status is not Status.CORROBORATED:
        return None
    e = label.evidence
    if e is None or e.opening_record_id != opening_id or not e.source_text_observation_ids:
        return None
    value = e.width_mm
    if value is None and opening_kind in (None, 'door') and e.semantic_kind in (None, 'door') and len(e.dimension_values_mm) == 1:
        value = e.dimension_values_mm[0]
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        return None
    return float(value)


def local_swing_width(frame, peers, drawings, callouts):
    """A unique painted swing and its unique internal figure own a local aperture."""
    from pb_source_quarter_swing_opening_kind_shadow import _witnesses, _leaf_evidence_id
    from pb_source_swing_figured_width_shadow import _callouts_in_witness
    from pb_opening_kind_authority import SOURCE_QUARTER_SWING_AND_RADIAL_LEAF
    def owns(f, w):
        a = f.origin_pt
        b = tuple(a[i] + f.width_pt*f.axis[i] for i in range(2))
        h = w['centre']
        # The hinge must adjoin a jamb; the drawn leaf need not terminate on
        # the opposite jamb (door leaf and rough opening are not identical).
        if min(math.dist(a,h),math.dist(b,h)) > 5.0:
            return False
        # At least one radial direction must follow the opening axis.
        for t in (w['open_tip'], w['closed_tip']):
            v = tuple(t[i]-h[i] for i in range(2))
            length = math.hypot(*v)
            if length > 0 and abs(sum(v[i]*f.axis[i] for i in range(2)))/length >= .9:
                if .65 <= length/f.width_pt <= 1.35:
                    return True
        return False
    candidates = []
    for w in _witnesses(drawings):
        if w['pattern'] != SOURCE_QUARTER_SWING_AND_RADIAL_LEAF or not owns(frame,w):
            continue
        if any(f.opening_id != frame.opening_id and owns(f,w) for f in peers):
            continue
        hits = _callouts_in_witness(w,callouts)
        if len(hits) == 1:
            candidates.append((w,hits[0]))
    if len(candidates) != 1:
        return None
    w,c = candidates[0]
    return c.value_mm, c.callout_id, _leaf_evidence_id('',w)
