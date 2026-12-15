"""Read machine-specific settings without putting their values in source."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read_setting(env_name: str, local_file: str, default: str = "") -> str:
    value = os.getenv(env_name, "").strip()
    if value:
        return value
    try:
        return (ROOT / local_file).read_text(encoding="utf-8").strip() or default
    except FileNotFoundError:
        return default


OUTPUT_DIR = read_setting("HKEX_OUTPUT_DIR", ".output_dir.local", str(ROOT / "output"))
