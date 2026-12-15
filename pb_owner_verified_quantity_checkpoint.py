"""Owner-private checkpoint of completed, source-verified quantity publication.

Only the pinned offline producer may write this receipt, after its ordinary
family reconciliation and exact customer gate. A checkpoint is resumed work,
not a fresh measurement, estimator approval, or benchmark score. No live
geometry authority object is serialized. On restore, verify the full sealed
run, family union and customer bijections again before publishing any file.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import sys

from pb_owner_native_page_checkpoint import _APP, _ROOT, _LIMIT, _private_directory, _read, _publish
from pb_source_closed_run_export import sealed_source_closed_run_from_dict, combine_source_closed_runs
from pb_customer_output_verification import verify_sealed_customer_output

_SCOPE_FIELDS = (
    'schema_version', 'project_id', 'workspace_id', 'source_path', 'source_sha256',
    'page_count', 'topology_pages', 'room_area_support_pages', 'topology_mode',
    'family_group', 'complete_project_handoff', 'source_positive_partial_page',
    'execution_pages', 'semantic_execution_pages', 'source_native_finish_text_shadow',
    'source_glyph_ledger_text_trust', 'viewport_wall_identity_links',
    'layered_plan_publication_enabled', 'layered_building_ceiling_totals_enabled',
    'chain_room_areas_enabled', 'source_grid_local_lattice_shadow',
)
_FAMILY_ROWS = {'floor_finish_area': 'verified_floor_finish_customer_rows',
                'wall_finish_area': 'verified_wall_finish_customer_rows',
                'ceiling_area': 'verified_ceiling_customer_rows'}
_ALLOWED_FAMILIES = {'floor_area', 'opening_area', 'opening_count', *_FAMILY_ROWS}
_PUBLICATION_CONTROL_FIELDS = (
    'layered_plan_publication_enabled', 'layered_building_ceiling_totals_enabled',
    'chain_room_areas_enabled', 'source_grid_local_lattice_shadow',
)


def quantity_checkpoint_scope(summary):
    if (summary.get('family_group') != 'all' or summary.get('complete_project_handoff') is not True
            or summary.get('source_positive_partial_page') is not None
            or 'owner_door_review' in summary or 'owner_door_approvals_template' in summary
            or type(summary.get('page_count')) is not int or summary['page_count'] <= 0
            or any(type(summary.get(field)) is not bool for field in _PUBLICATION_CONTROL_FIELDS)):
        return None
    return {field: summary.get(field) for field in _SCOPE_FIELDS}


def _address(scope):
    if scope is None or not os.environ.get(_ROOT) or not os.environ.get(_APP):
        return None
    import fitz
    import importlib.metadata as metadata
    dependencies = []
    for name in ('numpy', 'opencv-python', 'opencv-python-headless', 'shapely', 'fonttools'):
        try:
            dependencies.append((name, metadata.version(name)))
        except metadata.PackageNotFoundError:
            dependencies.append((name, None))
    context = json.dumps(['verified-quantity-publication-v2', os.environ[_APP], sys.version,
                          fitz.VersionBind, dependencies, scope], sort_keys=True,
                         allow_nan=False, separators=(',', ':')).encode()
    root = _private_directory(Path(os.environ[_ROOT]))
    key = _read(root / '.local-key', 32)
    if len(key) != 32:
        raise ValueError('invalid private quantity checkpoint key')
    return root / (hashlib.sha256(context).hexdigest() + '.quantity'), key, context


def _verify_rows(run, rows):
    if type(rows) is not list or any(type(row) is not dict for row in rows):
        raise ValueError('invalid quantity checkpoint customer rows')
    expected = {q.quantity_id for q in run.quantities if not q.abstained}
    report = verify_sealed_customer_output(run, rows)
    if (not expected or len(expected) != len(run.quantities)
            or len(rows) != len(expected) or report.customer_row_count != len(expected)
            or set(report.verified_quantity_ids) != expected):
        raise ValueError('quantity checkpoint is not exact customer bijection')


def _validated_opening_boxes(raw, scope):
    if type(raw) is not dict:
        raise ValueError('checkpoint opening suppression boxes missing')
    boxes = {}
    for key, values in raw.items():
        if (type(key) is not str or not key.isdecimal() or str(int(key)) != key
                or not 1 <= int(key) <= scope['page_count'] or type(values) is not list):
            raise ValueError('checkpoint opening suppression page invalid')
        page_boxes = []
        for box in values:
            if (type(box) is not list or len(box) != 4
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in box)
                    or box[0] > box[2] or box[1] > box[3]):
                raise ValueError('checkpoint opening suppression box invalid')
            page_boxes.append(tuple(float(v) for v in box))
        boxes[int(key)] = page_boxes
    return boxes


def _verified_publication(payload, scope):
    summary = payload['summary']
    if (quantity_checkpoint_scope(summary) != scope
            or summary.get('full_project_customer_first_gate') != 'PROJECT_VERIFIED'
            or summary.get('benchmark_score_granted') is not False
            or summary.get('frozen_v2_reconciliation_complete') is not False
            or summary.get('status') != 'source_attempt_recorded_unsealed'
            or summary.get('family_run_files') != {} or summary.get('family_run_ids') != {}
            or summary.get('combined_run_file') is not None or summary.get('customer_rows_file') is not None
            or summary.get('customer_rows_verified') is not False):
        raise ValueError('quantity checkpoint scope or prepublication gate mismatch')
    families = [(name, sealed_source_closed_run_from_dict(run)) for name, run in payload['families']]
    names = {name for name, _ in families}
    if not families or len(names) != len(families) or not names <= _ALLOWED_FAMILIES:
        raise ValueError('quantity checkpoint family universe invalid')
    combined = sealed_source_closed_run_from_dict(payload['combined'])
    for _, run in families:
        if run.project_id != scope['project_id'] or set(run.source_sha256s) != {scope['source_sha256']}:
            raise ValueError('quantity checkpoint family source mismatch')
    if (combined.project_id != scope['project_id'] or set(combined.source_sha256s) != {scope['source_sha256']}
            or combine_source_closed_runs(tuple(run for _, run in families), project_id=scope['project_id']).to_dict() != combined.to_dict()):
        raise ValueError('quantity checkpoint combined source mismatch')
    rows = payload['rows']
    _verify_rows(combined, rows)
    if any(row.get('workspace_id') != scope['workspace_id'] for row in rows):
        raise ValueError('quantity checkpoint workspace mismatch')
    subsets = payload['family_rows']
    if set(subsets) != set(_FAMILY_ROWS.values()):
        raise ValueError('quantity checkpoint family rows missing')
    by_name = dict(families)
    for family, name in _FAMILY_ROWS.items():
        subset = subsets[name]
        if family in names:
            _verify_rows(by_name[family], subset)
            if any(row.get('workspace_id') != scope['workspace_id'] for row in subset):
                raise ValueError('quantity checkpoint subset workspace mismatch')
        elif subset is not None:
            raise ValueError('quantity checkpoint orphan family customer rows')
    opening_boxes = _validated_opening_boxes(payload['issued_opening_boxes'], scope)
    opening_pages = {int(q.source_page) for name, run in families if name == 'opening_area'
                     for q in run.quantities if not q.abstained and q.source_page.isdecimal()}
    if (not set(opening_boxes) <= opening_pages
            or (opening_boxes and not scope['layered_building_ceiling_totals_enabled'])):
        raise ValueError('checkpoint opening suppression scope without an issued opening')
    return dict(summary=summary, family_runs=families, combined=combined,
                issued_opening_boxes=opening_boxes,
                verified_partial_customer_rows=rows, **subsets)


def save_verified_quantity_checkpoint(scope, *, summary, family_runs, combined, rows, family_rows,
                                      issued_opening_boxes=None):
    if scope is None or combined is None or rows is None:
        return False
    try:
        address = _address(scope)
        if address is None:
            return False
        target, key, context = address
        payload = dict(summary=summary, families=[(name, run.to_dict()) for name, run in family_runs],
                       combined=combined.to_dict(), rows=list(rows),
                       issued_opening_boxes={str(page): [list(box) for box in boxes]
                                             for page, boxes in (issued_opening_boxes or {}).items()},
                       family_rows={name: None if subset is None else list(subset) for name, subset in family_rows.items()})
        # Verify the serialized representation, not merely the in-memory objects.
        body = json.dumps(payload, allow_nan=False, separators=(',', ':')).encode()
        if len(body) + 32 > _LIMIT:
            return False
        _verified_publication(json.loads(body), scope)
        _publish(target, hmac.digest(key, context + body, 'sha256') + body)
        return True
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, RecursionError):
        # Optional restart assistance never overrides normal publication gates.
        return False


def load_verified_quantity_checkpoint(scope):
    try:
        address = _address(scope)
        if address is None:
            return None
        target, key, context = address
        if not target.exists():
            return None
        data = _read(target, _LIMIT)
        signature, body = data[:32], data[32:]
        if not hmac.compare_digest(signature, hmac.digest(key, context + body, 'sha256')):
            return None
        return _verified_publication(json.loads(body), scope)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, RecursionError):
        return None
