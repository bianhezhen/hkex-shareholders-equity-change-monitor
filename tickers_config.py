"""
Shared ticker-universe loader for the HKEX monitor scripts.

Keeps the ticker list out of code so the same universe is shared by
``generate_html.py``, ``generate_latest_html.py``, ``send_email.py`` and
``send_latest_email.py``. Mirrors the pattern used in the sibling
``hkex-buyback-monitor`` project.

Format of ``tickers.txt``:
  * One HK stock code per line (e.g. ``00700``).
  * Both plain numeric (``00700``) and dotted (``0700.HK``, ``00700.HK``)
    formats are accepted.  The ``.HK`` suffix is stripped automatically.
  * Optional company name/notes after the code are allowed
    (e.g. ``00700  腾讯控股`` or ``0700.HK	腾讯控股``).
  * Blank lines and lines starting with ``#`` are ignored.
  * Codes are auto-normalized to 5-digit zero-padded form, so ``700``,
    ``00700`` and ``0700.HK`` are all equivalent.

Override the default path by setting the ``TICKERS_FILE`` env var.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from project_config import ROOT

DEFAULT_TICKERS_FILE = ROOT / "tickers.txt"


def _tickers_path() -> Path:
    return Path(os.getenv("TICKERS_FILE", DEFAULT_TICKERS_FILE))


def load_tickers(path: str | os.PathLike | None = None) -> list[str]:
    """Load tickers from ``tickers.txt`` (or the given path).

    Returns a list of 5-digit stock codes in the order they appear in the
    file, with duplicates preserved (callers can dedup if they care).
    """
    p = Path(path) if path is not None else _tickers_path()
    if not p.exists():
        raise FileNotFoundError(
            f"tickers file not found: {p}. "
            "Copy tickers.example.txt to tickers.txt or set TICKERS_FILE."
        )

    out: list[str] = []
    # Match "00700", "700", "0700.HK", "00700.hk" — with optional name after whitespace.
    code_re = re.compile(r"^\s*(\d{1,5})(?:\.HK)?(?:\s+.*)?$", re.IGNORECASE)

    for line in p.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        # Strip any trailing comment like "00700  腾讯控股  # Tencent"
        if "#" in s:
            s = s.split("#", 1)[0].strip()
        if not s:
            continue

        # Accept "00700", "0700.HK", "00700 Tencent", "0700.HK\t腾讯控股" etc.
        m = code_re.match(s)
        if not m:
            continue
        out.append(m.group(1).zfill(5))

    return out


if __name__ == "__main__":
    ts = load_tickers()
    print(f"Loaded {len(ts)} tickers")
