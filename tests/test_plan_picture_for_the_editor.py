"""The plan laid under the 3D house: the right size, in the right place, and only for its own company."""
import io

import fitz
import pytest
from PIL import Image

from pb_plan_picture_for_the_editor import plan_pictures

SCALE = 0.1 / 2.8346


def sheet(turned=0):
    doc = fitz.open()
    page = doc.new_page(width=600, height=800)
    page.draw_rect(fitz.Rect(200, 300, 400, 450), color=None, fill=(1, 0, 0))
    page.set_rotation(turned)
    return doc.tobytes()


REPORT = {"pages": [{"page_index": 0, "regions": [{"polygon_pdf_pts": [[200, 300], [400, 300], [400, 450], [200, 450]]}]}]}


def design(*frames):
    return {"orderedGeometrySummary": {"planFrames": [
        {"levelId": lvl, "page": 0, "metresPerPt": SCALE, "fromX": x, "fromZ": z} for lvl, x, z in frames]}}


@pytest.mark.parametrize("turned", [0, 90, 270])
def test_a_dot_of_the_picture_is_its_place_in_the_house(turned):
    said, files = plan_pictures(sheet(turned), REPORT, design(("level-1", 2.0, 3.0)), "ws-1")
    row = said["storeys"][0]
    shot = Image.open(io.BytesIO(files["plan_picture_0.png"])).convert("RGB")
    assert shot.size == (row["widthPx"], row["heightPx"]) and max(shot.size) <= 3002
    dot = lambda x, y: shot.getpixel((round((x * SCALE - 2.0 - row["originX"]) / row["metresPerPx"]), round((y * SCALE - 3.0 - row["originZ"]) / row["metresPerPx"])))
    for x, y in ((202, 302), (398, 448), (202, 448), (398, 302)):
        assert dot(x, y) == (255, 0, 0)
    for x, y in ((198, 302), (402, 448), (202, 452), (398, 298)):
        assert dot(x, y) == (255, 255, 255)
    assert row["url"] == "/api/editor/workspaces/ws-1/plan-picture/0"


def test_one_plan_for_two_storeys_is_one_picture_in_two_places():
    said, files = plan_pictures(sheet(), REPORT, design(("level-1", 2.0, 3.0), ("level-2", 1.5, 3.0)))
    low, high = said["storeys"]
    assert len(files) == 1 and high["originX"] - low["originX"] == pytest.approx(0.5)


def test_no_picture_where_the_model_does_not_say_where_it_lies():
    assert plan_pictures(sheet(), REPORT, {}) == (None, {})


def test_the_picture_is_kept_with_the_house_and_the_last_one_goes(tmp_path):
    import json

    from pb_vr_local_suite_server import publish_workspace_to_local_vr

    scope = {k: "a" for k in ("workspaceId", "projectId", "documentId", "revisionId", "snapshotId", "sourceSha256", "modelRevision")}
    made = design(("level-1", 2.0, 3.0))
    publish = lambda picture: publish_workspace_to_local_vr("ws-pic", manifest={"scope": dict(scope)}, design_draft={"geometry": {"walls": []}},
                                                            workspaces_root=tmp_path, plan_picture=picture)
    folder = __import__("pathlib").Path(publish(plan_pictures(sheet(), REPORT, made))["workspace_dir"])
    row = json.loads((folder / "review_scene.json").read_text("utf8"))["planPicture"]["storeys"][0]
    assert (folder / "plan_picture_0.png").is_file() and row["url"] == f"/api/editor/workspaces/{folder.name}/plan-picture/0"
    assert row["metresPerPx"] == plan_pictures(sheet(), REPORT, made)[0]["storeys"][0]["metresPerPx"]          # not rounded with the rest
    publish(None)
    assert not (folder / "plan_picture_0.png").exists() and "planPicture" not in json.loads((folder / "review_scene.json").read_text("utf8"))
