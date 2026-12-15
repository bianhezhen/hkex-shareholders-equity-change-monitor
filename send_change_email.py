"""
Monitor HKEX DI changes for tickers in tickers.txt and send email notifications.

Compared with send_email.py (fixed range, always send), this script is aimed
at change monitoring:
  - default window is latest 1 day
  - only tickers with filings in the window are included
  - if no filings are found, no email is sent

Usage:
  python3 send_change_email.py
  python3 send_change_email.py --days 1
  python3 send_change_email.py --days 7
  python3 send_change_email.py --force-send
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta

from generate_html import fetch_digest_entries
from send_email import REPORT_CSS, send_html_email
from tickers_config import load_tickers


DEFAULT_DAYS_BACK = 1


def _build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Monitor HKEX DI changes and send email for recent window."
    )
    p.add_argument(
        "--days",
        type=int,
        default=DEFAULT_DAYS_BACK,
        help=f"Rolling window days back. Default: {DEFAULT_DAYS_BACK}.",
    )
    p.add_argument(
        "--force-send",
        action="store_true",
        help="Send email even when no filings are found in the window.",
    )
    return p


def _fmt_hkex_date(d) -> str:
    return d.strftime("%d/%m/%Y")


def _build_change_email_html(entries, start_s: str, end_s: str) -> str:
    today_str = datetime.now().strftime("%d/%m/%Y")

    parts = [
        "<html>",
        "<head>",
        "<meta charset='utf-8'>",
        f"<title>HKEX DI Change Monitor — {today_str}</title>",
        REPORT_CSS,
        "</head>",
        "<body>",
        f"<h1>HKEX 權益披露變動監控 — {today_str}</h1>",
        f"<p>監控區間：{start_s} 至 {end_s}</p>",
    ]

    changed = 0
    errors = []
    for entry in entries:
        status = entry["status"]
        sc = entry["stock_code"]
        if status == "ok":
            changed += 1
            parts.append(f"<h2>{entry['display_name']}(股份代號：{sc})</h2>")
            parts.append(entry["digest_html"])
        elif status.startswith("error:"):
            errors.append((sc, status[len("error:") :]))

    if changed == 0:
        parts.append("<p class='empty'>監控區間內沒有新的權益披露變動。</p>")

    if errors:
        parts.append("<h3>抓取錯誤</h3>")
        parts.append("<ul>")
        for sc, msg in errors[:20]:
            parts.append(f"<li>{sc}: {msg}</li>")
        if len(errors) > 20:
            parts.append(f"<li>... and {len(errors) - 20} more errors</li>")
        parts.append("</ul>")

    parts.append("</body></html>")
    return "\n".join(parts)


def main() -> None:
    args = _build_arg_parser().parse_args()
    days_back = args.days
    if days_back < 0:
        raise SystemExit("[error] days must be >= 0")

    tickers = load_tickers()
    if not tickers:
        raise SystemExit("[error] no tickers loaded from tickers.txt")

    today = datetime.now().date()
    start = today - timedelta(days=days_back)
    end = today
    start_s = _fmt_hkex_date(start)
    end_s = _fmt_hkex_date(end)

    print(f"HKEX 变动监控 window: {start_s} -> {end_s} ({days_back} day(s) back)")
    print(f"Scanning {len(tickers)} tickers from tickers.txt...")

    entries = fetch_digest_entries(tickers, start_s, end_s, max_workers=20)
    changed_entries = [e for e in entries if e["status"] == "ok"]

    print(f"Changed tickers: {len(changed_entries)}")

    if not changed_entries and not args.force_send:
        print("No changes found. Skip sending email.")
        return

    html_body = _build_change_email_html(entries, start_s, end_s)
    if days_back == 1:
        subject = f"HKEX 權益披露變動監控 — {start.isoformat()}"
    else:
        subject = f"HKEX 權益披露變動監控 — {start.isoformat()} 至 {end.isoformat()}"

    send_html_email(html_body, subject)


if __name__ == "__main__":
    main()
