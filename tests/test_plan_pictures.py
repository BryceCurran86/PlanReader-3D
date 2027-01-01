"""A plan given as a photo or picture becomes a sheet the reader can open."""
import io
from hashlib import sha256

import fitz
import pytest
from PIL import Image, ImageDraw

import pb_ordered_geometry_review_ui as ui
from pb_plan_pictures import is_picture, picture_as_pdf


def drawing(size=(1680, 1188), **how):
    im = Image.new("RGB", size, "white")
    ImageDraw.Draw(im).rectangle((200, 200, size[0] - 300, size[1] - 250), outline="black", width=9)
    out = io.BytesIO()
    im.save(out, how.pop("format", "PNG"), **how)
    return out.getvalue()


def test_a_picture_becomes_one_sheet_the_same_every_time():
    made = picture_as_pdf(drawing())
    assert made == picture_as_pdf(drawing())
    with fitz.open(stream=made, filetype="pdf") as doc:
        assert len(doc) == 1 and doc[0].rect.width > doc[0].rect.height and doc[0].get_images()


def test_a_phone_photo_is_stood_the_right_way_up():
    exif = Image.Exif()
    exif[0x0112] = 6                          # taken with the phone on its side
    with fitz.open(stream=picture_as_pdf(drawing(format="JPEG", exif=exif)), filetype="pdf") as doc:
        assert doc[0].rect.height > doc[0].rect.width


def test_every_page_of_a_scanned_tiff_is_kept():
    pages = [Image.new("L", (1700, 1200), shade) for shade in (255, 250, 245)]
    out = io.BytesIO()
    pages[0].save(out, "TIFF", save_all=True, append_images=pages[1:])
    with fitz.open(stream=picture_as_pdf(out.getvalue()), filetype="pdf") as doc:
        assert len(doc) == 3


def test_a_picture_that_cannot_be_read_says_what_to_do():
    with pytest.raises(ValueError, match="too small"):
        picture_as_pdf(drawing((700, 480)))
    with pytest.raises(ValueError, match="could not be opened"):
        picture_as_pdf(b"not a picture")


def test_the_review_opens_a_picture_and_still_checks_it_is_the_one_registered(tmp_path):
    path = tmp_path / "plan.jpg"
    path.write_bytes(drawing(format="JPEG"))
    sha = sha256(path.read_bytes()).hexdigest()
    source = ui.registered_review_source(path, workspace_id=1, document_id=2, registered_sha=sha)
    assert source.path.suffix == ".pdf" and source.digest == sha256(source.path.read_bytes()).hexdigest()
    assert is_picture(path) and source == ui.registered_review_source(path, workspace_id=1, document_id=2, registered_sha=sha)
    with pytest.raises(ValueError, match="changed"):
        ui.registered_review_source(path, workspace_id=1, document_id=2, registered_sha="0" * 64)
    other = tmp_path / "plan.docx"
    other.write_bytes(b"x")
    with pytest.raises(ValueError, match="photo or picture"):
        ui.registered_review_source(other, workspace_id=1, document_id=2, registered_sha=None)
