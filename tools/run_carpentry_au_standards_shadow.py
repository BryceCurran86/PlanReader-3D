#!/usr/bin/env python
"""Shadow-only CLI: build a carpentry AU standards review packet from callouts.

Never publishes commercial quantities. Usage:
  python -B tools/run_carpentry_au_standards_shadow.py --demo
  python -B tools/run_carpentry_au_standards_shadow.py --callout "WIND CLASS N3" --callout "..."
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pb_cursor_carpentry_au_standards_review_shadow import (  # noqa: E402
    build_carpentry_au_standards_review_packet,
)

_DEMO = [
    "SITE WIND CLASS N3 PER AS 4055",
    "WALL BRACING UNIT BU-A1 PLYWOOD SHEET 2400 LG 6.4 KN/M",
    "TD-01 FULL HEIGHT M12 CYCLONE ROD TRIPLE GRIP TO SLAB WITH WASHER; ROOF SCREW AND BATTEN PATH",
    "SPEEDBRACE BOTH SIDES OF RIDGE AT 45 DEG EVERY TRUSS WRAP TO TOP PLATE 12.5 M",
    "TRIPLE GRIP TRUSS TIE-DOWN 4.2 KN WIND CLASS N3 4 NAILS PER LEG 1.2MM GAUGE",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Run synthetic AU standards demo callouts")
    parser.add_argument(
        "--callout",
        action="append",
        default=[],
        help="Source callout text (repeatable)",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Optional JSON output path")
    args = parser.parse_args(argv)

    texts = list(args.callout)
    if args.demo:
        texts.extend(_DEMO)
    if not texts:
        parser.error("provide --demo and/or one or more --callout values")

    callouts = [(text, (float(i) * 10.0, float(i) * 10.0)) for i, text in enumerate(texts)]
    packet = build_carpentry_au_standards_review_packet(callouts)
    payload = packet.to_dict()
    rendered = json.dumps(payload, indent=2, sort_keys=True)
    if args.json_out is not None:
        args.json_out.write_text(rendered, encoding="utf-8")
    print(rendered)
    print(
        f"# shadow status={payload['status']} "
        f"takeoff_eligible={payload['takeoff_eligible']} "
        f"job_wind_class={payload.get('job_wind_class')} "
        f"holds={payload.get('holds')}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
