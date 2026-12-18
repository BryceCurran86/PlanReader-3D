"""CL04: sheets filed sideways or upside down are traced from an upright copy, with the map back to the original page.

Only quarter turns shown by the sheet's own reading direction are made. A page whose text does not clearly read one
way is left alone. The copy turns page content and nothing else; the registered original file is never changed.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from hashlib import sha256
from typing import Any, Mapping

import fitz

MIN_LETTERS = 200
MIN_SHARE = 0.6
MAX_OCR_PAGES = 12
MIN_OCR_PATHS = 400
OCR_DPI = 110
MIN_OCR_WORDS = 4
MAX_READ_BOXES = 60
MIN_AGREEING = 3
# Words any set of drawings prints somewhere on a sheet; only their number per reading direction is compared.
_DRAWING_WORDS = re.compile(
    r"\b(?:PLAN|FLOOR|GROUND|FIRST|ELEVATION|SECTION|SCALE|DATE|DRAWN|DRAWING|SHEET|PROJECT|CLIENT|REVISION|NOTES?|"
    r"BED(?:ROOM)?|BATH(?:ROOM)?|KITCHEN|LIVING|DINING|ENTRY|LAUNDRY|GARAGE|DECK|ROOF|COPYRIGHT|CONSTRUCTION|"
    r"DIMENSIONS?|ARCHITECTS?|STREET|NORTH|SOUTH|EAST|WEST)\b")


def native_turn(page: Any) -> int | None:
    """Clockwise quarter turn (0, 90, 180, 270) that makes the page's own text read upright; None when unclear."""
    letters: Counter[int] = Counter()
    frame = page.rotation_matrix
    for block in page.get_text("dict", flags=fitz.TEXT_PRESERVE_LIGATURES).get("blocks") or ():
        for line in block.get("lines") or ():
            dx, dy = line["dir"]
            angle = math.degrees(math.atan2(dx * frame.b + dy * frame.d, dx * frame.a + dy * frame.c)) % 360.0
            quarter = round(angle / 90.0) % 4
            if abs((angle - 90.0 * quarter + 180.0) % 360.0 - 180.0) <= 5.0:
                text = " ".join(str(span.get("text") or "") for span in line.get("spans") or ())
                letters[quarter] += sum(len(word) for word in re.findall(r"[A-Za-z]{3,}", text))
    total = sum(letters.values())
    if total < MIN_LETTERS:
        return None
    quarter, count = letters.most_common(1)[0]
    return (360 - 90 * quarter) % 360 if count >= MIN_SHARE * total else None


def native_turns(doc: Any) -> dict[int, int]:
    """Pages whose text reads sideways or upside down, with the turn that rights them."""
    found = {page.number: native_turn(page) for page in doc}
    return {number: turn for number, turn in found.items() if turn}


class _Reader:
    """Text boxes of an image, and the words in one box image."""

    def __init__(self) -> None:
        from rapidocr import RapidOCR

        # The line classifier would silently right upside-down lines, hiding what is being asked.
        self.engine = RapidOCR(params={"Global.use_cls": False, "Global.log_level": "error"})

    def boxes(self, image: Any) -> list[tuple[int, int, int, int]]:
        found = getattr(self.engine(image, use_det=True, use_cls=False, use_rec=False), "boxes", None)
        return [] if found is None else [
            (int(min(p[0] for p in b)), int(min(p[1] for p in b)), int(max(p[0] for p in b)) + 1, int(max(p[1] for p in b)) + 1)
            for b in found]

    def words(self, image: Any) -> str:
        result = self.engine(image, use_det=False, use_cls=False, use_rec=True)
        return " ".join(str(t) for t, s in zip(getattr(result, "txts", None) or (), getattr(result, "scores", None) or ())
                        if float(s) >= 0.7)


def lettering_turn(image: Any, reader: Any) -> int | None:
    """Clockwise turn that rights the lettering in a page image; None when it does not clearly read one way.

    The boxes' shape gives the axis. Only the largest are then read, both ways up, and drawing words are counted.
    """
    import numpy as np

    flat, tall = [], []
    for x0, y0, x1, y1 in reader.boxes(image):
        w, h = x1 - x0, y1 - y0
        if max(w, h) >= 2 * max(1, min(w, h)):
            (flat if w > h else tall).append((w * h, x0, y0, x1, y1))
    if max(len(flat), len(tall)) < 2 * max(MIN_OCR_WORDS, min(len(flat), len(tall))):
        return None
    sideways = len(tall) > len(flat)
    score = dict.fromkeys((90, 270) if sideways else (0, 180), 0)
    for _area, x0, y0, x1, y1 in sorted(tall if sideways else flat, reverse=True)[:MAX_READ_BOXES]:
        crop = image[max(0, y0 - 2):y1 + 2, max(0, x0 - 2):x1 + 2]
        for turn in score:
            score[turn] += len(_DRAWING_WORDS.findall(reader.words(np.ascontiguousarray(np.rot90(crop, -turn // 90))).upper()))
    best = max(score, key=lambda turn: score[turn])
    other = min(score.values())
    return best if score[best] >= MIN_OCR_WORDS and score[best] >= 3 * other else None


def outlined_turns(doc: Any, reader: Any = None) -> dict[int, int]:
    """The same for drawings whose lettering is drawn, not text.

    A sheet too sparse to judge takes the set's turn only when at least ``MIN_AGREEING`` sheets of its size were judged
    and every judged sheet in the set agrees.
    """
    import numpy as np

    judged: dict[int, int] = {}
    sizes: dict[int, tuple[int, int]] = {}
    looked = 0
    for page in doc:
        if native_turn(page) is not None or len(page.get_cdrawings()) < MIN_OCR_PATHS:
            continue
        looked += 1
        if looked > MAX_OCR_PAGES:
            break
        reader = reader or _Reader()
        pix = page.get_pixmap(dpi=OCR_DPI, alpha=False)
        turn = lettering_turn(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n), reader)
        sizes[page.number] = (round(page.rect.width), round(page.rect.height))
        if turn is not None:
            judged[page.number] = turn
    out = {number: turn for number, turn in judged.items() if turn}
    if len(set(judged.values())) == 1 and out:
        turn = next(iter(out.values()))
        for number, size in sizes.items():
            if number not in judged and sum(sizes[n] == size for n in judged) >= MIN_AGREEING:
                out[number] = turn
    return dict(sorted(out.items()))


def upright_pdf(payload: bytes, turns: Mapping[int, int]) -> bytes:
    """The same document with the given pages turned clockwise; always the same bytes for the same input."""
    with fitz.open(stream=payload, filetype="pdf") as doc:
        for number, turn in sorted(turns.items()):
            page = doc[number]
            page.set_rotation((page.rotation + turn) % 360)
            page.remove_rotation()
        return doc.tobytes(no_new_id=True)


def to_original_matrix(turn: int, width: float, height: float) -> list[float]:
    """PDF matrix taking a point on the upright page to the original page as displayed (``width`` x ``height``)."""
    return [float(v) for v in {0: (1, 0, 0, 1, 0, 0), 90: (0, -1, 1, 0, 0, height), 180: (-1, 0, 0, -1, width, height),
                               270: (0, 1, -1, 0, width, 0)}[turn]]


def orientation_record(payload: bytes, upright: bytes, turns: Mapping[int, int]) -> dict[str, Any]:
    """What was turned, and how a traced point goes back to the registered original."""
    with fitz.open(stream=payload, filetype="pdf") as doc:
        return {"basis": "sheet_reading_direction", "upright_copy_sha256": sha256(upright).hexdigest(),
                "pages": [{"page_index": n, "turned_clockwise_deg": t,
                           "upright_to_original_matrix": to_original_matrix(t, doc[n].rect.width, doc[n].rect.height)}
                          for n, t in sorted(turns.items())]}


def drawn_upright(payload: bytes, report: Mapping[str, Any]) -> bytes:
    """The document the report's coordinates belong to: the original, or its upright copy rebuilt from it."""
    record = report.get("sheet_orientation")
    if not record:
        return payload
    upright = upright_pdf(payload, {int(p["page_index"]): int(p["turned_clockwise_deg"]) for p in record["pages"]})
    if sha256(upright).hexdigest() != record["upright_copy_sha256"]:
        raise ValueError("upright_copy_does_not_match_report")
    return upright


def with_original_digest(value: Any, upright_digest: str, original_digest: str) -> Any:
    """Name the registered original as the source throughout a report traced from its upright copy."""
    if isinstance(value, dict):
        return {k: with_original_digest(v, upright_digest, original_digest) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(with_original_digest(v, upright_digest, original_digest) for v in value)
    return original_digest if value == upright_digest else value
