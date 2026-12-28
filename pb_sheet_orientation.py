"""CL04: sheets filed sideways or upside down are traced from an upright copy, with the map back to the original page.

Quarter turns follow the sheet's own reading direction and small skews its own text or ruled lines. A page that does
not clearly show either is left alone. The copy turns page content and nothing else; the registered original file is
never changed.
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
MAX_SKEW_DEG = 3.5
MIN_SKEW_DEG = 0.02        # below this a 1 m plan drifts by less than half a millimetre on paper
MIN_SCAN_SKEW_DEG = 0.1    # a scan's angle is only known to a few hundredths of a degree
MIN_LINE_PT = 20.0
MIN_LINES_PT = 3000.0
MIN_LINE_SHARE = 0.5
MAX_SKEW_PATHS = 4000
SCAN_DPI = 150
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


def _shared_angle(angles: Any, weights: Any, share: float) -> float | None:
    """The one small angle (degrees) that at least ``share`` of the weight lies along; None when there is none."""
    import numpy as np

    a, w = np.asarray(angles, dtype=float), np.asarray(weights, dtype=float)
    near = np.abs(a) <= MAX_SKEW_DEG + 0.5
    if not near.any():
        return None
    bins, edges = np.histogram(a[near], bins=160, range=(-4.0, 4.0), weights=w[near])
    k = int((bins + np.append(bins[1:], 0.0)).argmax())
    held = (a >= edges[k] - 0.025) & (a <= edges[k] + 0.125)
    if w[held].sum() < share * w.sum():
        return None
    order = np.argsort(a[held])
    total = np.cumsum(w[held][order])
    angle = float(a[held][order][np.searchsorted(total, total[-1] / 2.0)])
    return angle if abs(angle) <= MAX_SKEW_DEG else None


def _off_axis(dx: float, dy: float) -> float:
    return (math.degrees(math.atan2(dy, dx)) + 45.0) % 90.0 - 45.0


def _lines_up_at(ink: Any) -> float | None:
    """The angle a scan's ruled lines fall into rows and columns at, or None when no angle stands out."""
    import cv2
    import numpy as np

    size = 1400.0 / max(ink.shape)
    small = cv2.resize(ink, None, fx=size, fy=size, interpolation=cv2.INTER_AREA).astype(np.float32) if size < 1.0 else ink.astype(np.float32)
    h, w = small.shape
    angles = np.arange(-MAX_SKEW_DEG, MAX_SKEW_DEG + 0.01, 0.1)

    def sharp(angle: float) -> float:
        turned = cv2.warpAffine(small, cv2.getRotationMatrix2D((w / 2, h / 2), float(angle), 1.0), (w, h))
        return float(sum(np.square(np.diff(turned.sum(axis=axis))).sum() for axis in (0, 1)))

    scores = np.array([sharp(a) for a in angles])
    best = int(scores.argmax())
    apart = scores[np.abs(angles - angles[best]) > 0.45]
    return float(angles[best]) if 0 < best < len(angles) - 1 and scores[best] >= 1.5 * apart.max() else None


def scan_skew(gray: Any) -> float | None:
    """Skew of a scanned sheet from its long ruled lines, refined on where its ink lines up."""
    import cv2
    import numpy as np

    ink = (gray < 160).astype(np.uint8) * 255
    found = cv2.HoughLinesP(ink, 1, np.pi / 1800, 200, minLineLength=200, maxLineGap=3)
    coarse = None
    if found is not None:
        seg = found.reshape(-1, 4).astype(float)
        d = seg[:, 2:] - seg[:, :2]
        coarse = _shared_angle([_off_axis(x, y) for x, y in d], np.hypot(d[:, 0], d[:, 1]), MIN_LINE_SHARE)
    if coarse is None:
        coarse = _lines_up_at(ink)                      # blur breaks a tilted line into steps no two of which agree
    if coarse is None:
        return None
    h, w = ink.shape

    def sharpness(angle: float) -> float:
        turned = cv2.warpAffine(ink, cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0), (w, h)).astype(np.float32)
        return float(sum(np.square(np.diff(turned.sum(axis=axis))).sum() for axis in (0, 1)))
    tried = [coarse + step / 50.0 for step in range(-8, 9)]
    return max(tried, key=sharpness)


def page_skew(page: Any) -> float:
    """Degrees clockwise the displayed sheet is tilted from square, 0.0 when straight or not clearly tilted."""
    frame = page.rotation_matrix
    angles, weights = [], []
    for block in page.get_text("dict", flags=fitz.TEXT_PRESERVE_LIGATURES).get("blocks") or ():
        for line in block.get("lines") or ():
            dx, dy = line["dir"]
            letters = sum(len(word) for span in line.get("spans") or () for word in re.findall(r"[A-Za-z]{3,}", str(span.get("text") or "")))
            if letters:
                angles.append(_off_axis(dx * frame.a + dy * frame.c, dx * frame.b + dy * frame.d))
                weights.append(letters)
    if sum(weights) >= MIN_LETTERS:
        skew = _shared_angle(angles, weights, MIN_SHARE)
        return skew if skew is not None and abs(skew) >= MIN_SKEW_DEG else 0.0
    angles, weights = [], []
    paths = page.get_cdrawings()
    for path in paths[::1 + len(paths) // MAX_SKEW_PATHS]:   # an even sample: a tilt shows in every part of a sheet
        for item in path.get("items") or ():
            if item[0] == "l":
                dx, dy = item[2][0] - item[1][0], item[2][1] - item[1][1]
                length = math.hypot(dx, dy)
                if length >= MIN_LINE_PT:
                    angles.append(_off_axis(dx * frame.a + dy * frame.c, dx * frame.b + dy * frame.d))
                    weights.append(length)
    if sum(weights) >= MIN_LINES_PT:
        skew = _shared_angle(angles, weights, MIN_LINE_SHARE)
        return skew if skew is not None and abs(skew) >= MIN_SKEW_DEG else 0.0
    if not page.get_images():
        return 0.0
    import numpy as np

    pix = page.get_pixmap(dpi=SCAN_DPI, colorspace=fitz.csGRAY, alpha=False)
    skew = scan_skew(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, :pix.width])
    return skew if skew is not None and abs(skew) >= MIN_SCAN_SKEW_DEG else 0.0


def page_skews(doc: Any) -> dict[int, float]:
    """Tilted pages, with the degrees clockwise each is off square."""
    found = {page.number: page_skew(page) for page in doc}
    return {number: skew for number, skew in found.items() if skew}


def _straighten(page: Any, skew: float) -> None:
    """Turn an unrotated page's content anticlockwise by ``skew`` about the middle of its box."""
    page.clean_contents()
    doc, box = page.parent, page.cropbox
    centre = fitz.Point((box.x0 + box.x1) / 2, page.mediabox.y1 - (box.y0 + box.y1) / 2)   # PDF axes, y up
    c, s = math.cos(math.radians(skew)), math.sin(math.radians(skew))
    x, y = centre
    head = f"q {c:.12f} {s:.12f} {-s:.12f} {c:.12f} {x - c * x + s * y:.9f} {y - s * x - c * y:.9f} cm\n"
    stream = page.get_contents()[0]
    doc.update_stream(stream, head.encode() + doc.xref_stream(stream) + b"\nQ")


def upright_pdf(payload: bytes, turns: Mapping[int, int], skews: Mapping[int, float] | None = None) -> bytes:
    """The same document with the given pages turned and squared up; always the same bytes for the same input."""
    skews = skews or {}
    with fitz.open(stream=payload, filetype="pdf") as doc:
        for number in sorted({*turns, *skews}):
            page = doc[number]
            page.set_rotation((page.rotation + turns.get(number, 0)) % 360)
            page.remove_rotation()
            if skews.get(number):
                _straighten(page, skews[number])
        return doc.tobytes(no_new_id=True)


def to_original_matrix(turn: int, width: float, height: float, skew: float = 0.0) -> list[float]:
    """PDF matrix taking a point on the upright page to the original page as displayed (``width`` x ``height``)."""
    quarter = fitz.Matrix(*{0: (1, 0, 0, 1, 0, 0), 90: (0, -1, 1, 0, 0, height), 180: (-1, 0, 0, -1, width, height),
                            270: (0, 1, -1, 0, width, 0)}[turn])
    if not skew:
        return [float(v) for v in quarter]
    x, y = (height / 2, width / 2) if turn % 180 else (width / 2, height / 2)
    c, s = math.cos(math.radians(skew)), math.sin(math.radians(skew))
    tilt = fitz.Matrix(c, s, -s, c, x - c * x + s * y, y - s * x - c * y)
    return [float(v) for v in tilt * quarter]


def orientation_record(payload: bytes, upright: bytes, turns: Mapping[int, int],
                       skews: Mapping[int, float] | None = None) -> dict[str, Any]:
    """What was turned, and how a traced point goes back to the registered original."""
    skews = skews or {}
    with fitz.open(stream=payload, filetype="pdf") as doc:
        return {"basis": "sheet_reading_direction", "upright_copy_sha256": sha256(upright).hexdigest(),
                "pages": [{"page_index": n, "turned_clockwise_deg": turns.get(n, 0), "skew_removed_deg": skews.get(n, 0.0),
                           "upright_to_original_matrix": to_original_matrix(
                               turns.get(n, 0), doc[n].rect.width, doc[n].rect.height, skews.get(n, 0.0))}
                          for n in sorted({*turns, *skews})]}


def drawn_upright(payload: bytes, report: Mapping[str, Any]) -> bytes:
    """The document the report's coordinates belong to: the original, or its upright copy rebuilt from it."""
    record = report.get("sheet_orientation")
    if not record:
        return payload
    upright = upright_pdf(payload, {int(p["page_index"]): int(p["turned_clockwise_deg"]) for p in record["pages"]},
                          {int(p["page_index"]): float(p.get("skew_removed_deg") or 0.0) for p in record["pages"]})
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
