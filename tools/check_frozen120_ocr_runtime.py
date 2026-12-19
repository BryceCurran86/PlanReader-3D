"""Local-only readiness smoke check for the source-owned OCR issuers.

Use synthetic pixels, never customer PDFs, and run in a short-lived process so
ONNX model memory is released before the benchmark's worker admission check.
"""
from __future__ import annotations

import json
from importlib.metadata import version


def verify_runtime() -> dict[str, str]:
    from PIL import Image, ImageDraw, ImageFont
    from pb_portable_raster_ocr_authority import RapidOCRBackend

    backend = RapidOCRBackend()
    if not backend.is_available():
        raise ValueError("RapidOCR/ONNX Runtime unavailable in benchmark Python")
    # Actual inference catches missing/corrupt model assets and incompatible
    # installations, rather than treating a successful import as readiness.
    image = Image.new("RGB", (480, 128), "white")
    ImageDraw.Draw(image).text((20, 24), "ROOM 1234", fill="black",
                               font=ImageFont.load_default(size=48))
    for dpi in (360, 540):
        lines = backend.extract_lines(image, dpi=dpi)
        if not any(line.text.strip() and line.confidence is not None for line in lines):
            raise ValueError("RapidOCR synthetic inference produced no recognized text")
    return {"rapidocr": version("rapidocr"), "onnxruntime": version("onnxruntime")}


def main() -> int:
    try:
        versions = verify_runtime()
    except Exception as exc:
        # A local capability failure must not be represented as a measured
        # room abstention or silently downgrade to another OCR backend.
        print(json.dumps({"status": "UNAVAILABLE", "error_type": type(exc).__name__}))
        return 2
    print(json.dumps({"status": "VERIFIED", **versions}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
