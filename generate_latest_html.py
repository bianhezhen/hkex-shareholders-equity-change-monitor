"""
Generate an HKEX DI HTML report for the "latest" rolling window.

Mirror of send_latest_email.py, but writes the report to a local HTML file
instead of sending an email. Useful for quick terminal runs, previewing the
output before emailing, or archiving daily snapshots to disk.

Reuses generate_html.generate_html_report — only the date range is computed
dynamically (last ``DAYS_BACK`` days ending today).

Typical usage:
  python3 generate_latest_html.py                # default DAYS_BACK
  python3 generate_latest_html.py --days 1       # yesterday only
  python3 generate_latest_html.py --days 30      # last 30 days
  python3 generate_latest_html.py 00700 09988    # only selected tickers
  python3 generate_latest_html.py --days 7 -o custom.html
"""

import os
import argparse
from datetime import datetime, timedelta

from generate_html import generate_html_report
from project_config import OUTPUT_DIR
from tickers_config import load_tickers


# ---------------------------- Config ----------------------------
DAYS_BACK = 7


def _build_arg_parser():
    p = argparse.ArgumentParser(
        description="Generate HKEX DI HTML report for latest N days."
    )
    p.add_argument(
        "--days",
        type=int,
        default=DAYS_BACK,
        help=f"Rolling window days back. Default: {DAYS_BACK}.",
    )
    p.add_argument(
        "-o",
        "--output",
        help="Output HTML path. Default: OUTPUT_DIR/hkex_latest_<start>_to_<end>.html",
    )
    p.add_argument(
        "tickers",
        nargs="*",
        help="HK stock codes to include. Default: load from tickers.txt.",
    )
    return p


def _fmt_hkex_date(d):
    """Format a date as 'DD/MM/YYYY' for HKEX NSAllFormList URLs."""
    return d.strftime("%d/%m/%Y")


def main():
    args = _build_arg_parser().parse_args()
    days_back = args.days
    if days_back < 0:
        raise SystemExit("[error] days must be >= 0")

    today = datetime.now().date()
    start = today - timedelta(days=days_back)
    end = today
    start_s = _fmt_hkex_date(start)
    end_s = _fmt_hkex_date(end)

    if args.tickers:
        tickers = []
        for raw in args.tickers:
            for part in raw.split(","):
                s = part.strip()
                if not s:
                    continue
                if s.isdigit():
                    s = s.zfill(5)
                tickers.append(s)
    else:
        tickers = load_tickers()
    print(f"HKEX 最新披露 window: {start_s} → {end_s}  ({days_back} day(s) back)")
    print(f"Scanning {len(tickers)} tickers...")

    # Output filename encodes today's date + the window width so repeated
    # runs don't clobber each other.
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    if args.output:
        output_path = args.output
    elif days_back == 1:
        output_path = os.path.join(OUTPUT_DIR, f"hkex_latest_{start.isoformat()}.html")
    else:
        output_path = os.path.join(
            OUTPUT_DIR,
            f"hkex_latest_{start.isoformat()}_to_{end.isoformat()}.html",
        )

    generate_html_report(tickers, start_s, end_s, output_path)


if __name__ == "__main__":
    main()
