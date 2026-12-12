"""Actual legacy viewer must not fill missing dimensions or offsets."""
import pytest
import pb_planreader_3d_app as app


def render(monkeypatch, masses=(), openings=(), zones=()):
    def query(sql, args):
        if "FROM model_masses" in sql:
            return list(masses)
        if "FROM model_openings" in sql:
            return list(openings)
        return list(zones)
    monkeypatch.setattr(app, "lquery", query)
    return app.build_3d_figure(1)


def mass(**kw):
    return dict(id=1, label="Mass", x=0, y=0, z=0, width=5, depth=4,
                height=3, confidence="Measured", geometry_provenance="user_confirmed") | kw


def opening(**kw):
    return dict(id=2, mass_id=1, label="Door", face="Front", offset_x=1,
                offset_z=0, width=.9, height=2.1, geometry_provenance="user_confirmed") | kw


def meshes(fig):
    return [t.name for t in fig.data if t.type=="mesh3d"]


@pytest.mark.parametrize("patch", [{"height":None},{"height":2.7,"confidence":"Assumed"},{"height":2.7,"confidence":"Derived"}])
def test_missing_or_unverified_mass_height_is_not_extruded(monkeypatch, patch):
    fig=render(monkeypatch,[mass(**patch)],[opening()])
    assert not meshes(fig)
    assert len(fig.layout.meta["unresolved_geometry"])==2


@pytest.mark.parametrize("patch", [{"width":None},{"height":None},{"offset_x":None},{"offset_z":None},{"face":None},{"offset_x":4.9},{"height":float("nan")}])
def test_unknown_or_invalid_opening_is_not_invented(monkeypatch, patch):
    fig=render(monkeypatch,[mass()],[opening(**patch)])
    assert "Door" not in meshes(fig)
    assert fig.layout.meta["unresolved_geometry"][0]["kind"]=="opening"


def test_recorded_geometry_retained(monkeypatch):
    fig=render(monkeypatch,[mass()],[opening()])
    assert "Mass" in meshes(fig) and "Door" in meshes(fig)
    assert not fig.layout.meta["unresolved_geometry"]
    op=next(t for t in fig.data if t.name=="Door")
    assert min(op.x)==1 and max(op.x)==1.9


def test_mapped_zone_is_plan_only_not_default_extrusion(monkeypatch):
    fig=render(monkeypatch,zones=[dict(id=3, name="Zone", view_type="plan",
        px_per_m=100,x_px=0,y_px=0,w_px=400,h_px=300,wall_height_m=2.7)])
    assert not meshes(fig)
    assert fig.layout.meta["unresolved_geometry"][0]["kind"]=="zone"
