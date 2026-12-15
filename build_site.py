"""Package approved reports for GitHub Pages, independently of local output/."""

import argparse
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
ARCHIVES = {
    "hkex_di_20260411.html": "4996cf57c6f8522fe9d3787c57b6788d02404bfdfa015a421f7b52b7076c02f1",
    "hkex_latest_2026-03-12_to_2026-04-11.html": "e53499b1899f044a4b4585b9906de91a7c1da7f5b531f97dc13a785810e29169",
}


def build(dest: Path, refresh_data: bool = False):
    docs = ROOT / "docs"
    # A new directory keeps stale reports, config files and caches out of Pages.
    dest.mkdir(parents=True, exist_ok=False)
    if docs.is_symlink() or (docs / "index.html").is_symlink():
        raise ValueError("Pages sources must not be symlinks")
    index = (docs / "index.html").read_text(encoding="utf-8")
    for name, digest in ARCHIVES.items():
        source = docs / name
        if source.is_symlink() or f'href="{name}"' not in index:
            raise ValueError(f"Invalid archive or missing link: {name}")
        data = source.read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Archive has changed: {name}")
        (dest / name).write_bytes(data)
    if refresh_data:
        from market_reports import refresh

        if index.count("<!-- latest -->") != 1:
            raise ValueError("Missing report navigation placeholder")
        nav = refresh(dest, datetime.now(ZoneInfo("Asia/Hong_Kong")), ROOT / "market-cache")
        index = index.replace("<!-- latest -->", nav)
    (dest / "index.html").write_text(index, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=Path("site"))
    parser.add_argument("--refresh", action="store_true", help="Include current public market reports")
    args = parser.parse_args()
    build(args.dest, args.refresh)
