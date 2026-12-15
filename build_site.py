"""Package approved reports for GitHub Pages, independently of local output/."""

import argparse
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARCHIVES = {
    "hkex_di_20260411.html": "4996cf57c6f8522fe9d3787c57b6788d02404bfdfa015a421f7b52b7076c02f1",
    "hkex_latest_2026-03-12_to_2026-04-11.html": "e53499b1899f044a4b4585b9906de91a7c1da7f5b531f97dc13a785810e29169",
}


def build(dest: Path):
    docs = ROOT / "docs"
    # A new directory keeps stale reports, config files and caches out of Pages.
    dest.mkdir(parents=True, exist_ok=False)
    index = (docs / "index.html").read_text(encoding="utf-8")
    for name, digest in ARCHIVES.items():
        source = docs / name
        if source.is_symlink() or f'href="{name}"' not in index:
            raise ValueError(f"Invalid archive or missing link: {name}")
        data = source.read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Archive has changed: {name}")
        (dest / name).write_bytes(data)
    (dest / "index.html").write_text(index, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=Path("site"))
    args = parser.parse_args()
    build(args.dest)
