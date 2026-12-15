import json
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from pb_structural_procurement_panel import review_payload, render_structural_procurement_review


def payload():
    return {
        "members": [{"member": {"member_id": "L1", "material_key": "LVL",
                                "length_mm": 1800, "evidence_id": "schedule:L1"},
                     "role": "lintel", "host_id": "D1", "schedule_id": "S01",
                     "host_evidence_id": "plan:D1"}],
        "required_hosts": [["lintel", "D1"], ["reinforcement", "slab1"]],
        "stock_options": [{"material_key": "LVL", "length_mm": 2400,
                           "price_cents": 4500, "rate_evidence_id": "supplier:1",
                           "currency": "AUD"}],
        "kerf_mm": 3,
    }


def test_explicit_payload():
    r = review_payload(payload())
    assert r.missing_hosts == ("reinforcement:slab1",)
    assert r.procurement.allocated_cost_cents == 4500
    assert r.procurement.allocations[0].offcut_mm == 597
    assert not r.commercial_projection_allowed


def test_no_implicit_inputs():
    with pytest.raises(ValueError):
        review_payload({})
    p = payload()
    p["required_hosts"] = []
    with pytest.raises(ValueError):
        review_payload(p)


class FakeUI:
    def __init__(self, upload):
        self.upload = upload
        self.messages = []
        self.tables = []
    def expander(self, *args, **kwargs):
        return nullcontext()
    def file_uploader(self, *args, **kwargs):
        return self.upload
    def dataframe(self, rows, **kwargs):
        self.tables.append(rows)
    def __getattr__(self, name):
        return lambda message: self.messages.append((name, message))


def test_review_panel_displays_partial_subtotal_and_missing_host():
    data = json.dumps(payload()).encode()
    ui = FakeUI(SimpleNamespace(size=len(data), getvalue=lambda: data))
    app = SimpleNamespace(st=ui, pd=SimpleNamespace(DataFrame=lambda rows: rows))
    render_structural_procurement_review(app, {"id": 1})
    assert ("write", "Allocated stock subtotal: AUD 45.00") in ui.messages
    assert ("write", "Missing hosts: reinforcement:slab1") in ui.messages
    assert ui.tables[0][0]["Offcut mm"] == 597


def test_no_upload_no_cost():
    ui = FakeUI(None)
    render_structural_procurement_review(SimpleNamespace(st=ui), {"id": 1})
    assert not ui.tables
    assert not any("subtotal" in msg for _, msg in ui.messages)
