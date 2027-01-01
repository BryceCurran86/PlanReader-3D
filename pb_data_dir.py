"""Where PlanReader keeps what people save: the lasting disk when one is set (PLANREADER_DATA_DIR), else ``planreader_data`` beside the program."""
from __future__ import annotations

import os
from pathlib import Path


def planreader_data_dir() -> Path:
    chosen = os.environ.get("PLANREADER_DATA_DIR", "").strip()
    return Path(chosen) if chosen else Path(__file__).resolve().parent / "planreader_data"


def vr_hosted() -> bool:
    """Whether the 3D editor is being served to the internet by ``pb_planreader_server.py`` rather than to this computer's own network."""
    return os.environ.get("PLANREADER_VR_HOSTED") == "1"


def public_studio_url() -> str:
    """The web address of the 3D editor online. Render gives its own address in RENDER_EXTERNAL_URL; PLANREADER_PUBLIC_URL is for an own domain."""
    base = (os.environ.get("PLANREADER_PUBLIC_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    return f"{base}/studio"
