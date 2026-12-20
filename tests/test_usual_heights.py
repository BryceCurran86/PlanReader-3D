"""Heights the estimator saves once are used where a plan prints none, and nothing is used until they are saved."""
import pb_ordered_geometry_review_ui as ui
from pb_residential_heights_ceilings import entered_wall_height, wall_heights_entered


def test_saved_once_and_read_back(tmp_path, monkeypatch):
    monkeypatch.setenv("PLANREADER_DATA_DIR", str(tmp_path / "data"))
    assert ui.usual_heights() == {}
    ui.save_usual_heights({"wall": 2700, "door": 2040, "window": 0})
    assert ui.usual_heights() == {"wall": 2700.0, "door": 2040.0}
    (tmp_path / "data" / "usual_heights.json").write_text("not json", encoding="utf-8")
    assert ui.usual_heights() == {}


def test_a_height_typed_for_one_page_wins_over_the_usual_one():
    with wall_heights_entered({-1: 2700, 3: 2400}):
        assert (entered_wall_height(3), entered_wall_height(8)) == (2400.0, 2700.0)
    assert entered_wall_height(3) is None


def test_the_review_uses_the_saved_heights(tmp_path, monkeypatch):
    from hashlib import sha256

    from pb_residential_heights_ceilings import entered_opening_heights

    monkeypatch.setenv("PLANREADER_DATA_DIR", str(tmp_path))
    pdf = tmp_path / "plan.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    digest = sha256(pdf.read_bytes()).hexdigest()
    source = ui.ReviewSource(pdf, digest, 1, 1)
    seen = []

    def run(_path, **_kw):
        seen.append((entered_wall_height(0), dict(entered_opening_heights())))
        return {"controller": ui.CONTROLLER_VERSION, "source_sha256": digest, "quantity_authorized": False, "commercial_publishable": False,
                "pages": [], "page_selection": []}

    monkeypatch.setattr(ui, "run_ordered_geometry", run)
    session = {}
    ui.ordered_review_report(session, source, launch=True)
    ui.save_usual_heights({"wall": 2700, "door": 2040})
    ui.ordered_review_report(session, source, launch=True)
    assert seen == [(None, {}), (2700.0, {"door": 2040.0})]
