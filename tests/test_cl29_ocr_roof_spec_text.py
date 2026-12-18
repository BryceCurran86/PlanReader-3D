"""CL29/CL30: printed roof specs on outlined-text elevations are read from OCR text."""
import fitz

from pb_residential_heights_ceilings import ocr_text_of_outlined_pages
from pb_residential_roof_exterior_costing import extract_and_measure_roof_exterior_envelope


def _blank_set(tmp_path):
    doc = fitz.open()
    doc.new_page()
    doc.new_page()
    path = tmp_path / "set.pdf"
    doc.save(path)
    return path


def test_ocr_text_supplies_pitch_and_material(tmp_path):
    path = _blank_set(tmp_path)
    reg = {"sheets": [{"page_index": 1, "role": "elevation"}]}
    plain = extract_and_measure_roof_exterior_envelope(path, regions=[], mm_per_pt=None, wall_height_mm=None, registration=reg)
    read = extract_and_measure_roof_exterior_envelope(
        path, regions=[], mm_per_pt=None, wall_height_mm=None, registration=reg,
        ocr_page_text={1: "CONCRETE ROOF TILES\n@ 22.5° ROOF PITCH"},
    )
    assert plain["roof_and_drainage"]["main_pitch_degrees"] is None
    assert plain["roof_and_drainage"]["roof_material"] == "unspecified_roof_sheeting"
    assert read["roof_and_drainage"]["main_pitch_degrees"] == 22.5
    assert read["roof_and_drainage"]["roof_material"] == "roof_tiles"


def test_ocr_text_only_for_pages_without_native_text(tmp_path):
    doc = fitz.open()
    doc.new_page()
    page = doc.new_page()
    for i in range(30):
        page.insert_text((20, 20 + 12 * i), f"NATIVE WORD {i}", fontsize=8)
    path = tmp_path / "set.pdf"
    doc.save(path)

    class Engine:
        calls = 0

        def __call__(self, img):
            Engine.calls += 1

            class R:
                txts = ("@ 30° ROOF PITCH",)
                boxes = ([(0, 0), (10, 0), (10, 5), (0, 5)],)
            return R()

    out = ocr_text_of_outlined_pages(path, [0, 1], Engine())
    assert list(out) == [0] and "ROOF PITCH" in out[0]
    assert ocr_text_of_outlined_pages(path, [0, 1], None) == {}


def test_zincalume_flashing_is_not_roof_covering(tmp_path):
    path = _blank_set(tmp_path)
    reg = {"sheets": [{"page_index": 1, "role": "elevation"}]}
    read = extract_and_measure_roof_exterior_envelope(
        path, regions=[], mm_per_pt=None, wall_height_mm=None, registration=reg,
        ocr_page_text={1: "ZINCALUME FLASHING\nCONCRETE ROOF TILES\nCOLORBOND FASCIA\nTRUSSES TO ROOF"},
    )
    assert read["roof_and_drainage"]["roof_material"] == "roof_tiles"
