"""
Send an HKEX DI email for the "latest" rolling window across a ticker list.

Unlike send_email.py (which uses a fixed user-configured date range to build
a full "by company" report), this script automatically computes a window of
the last ``DAYS_BACK`` days ending today. Any ticker with zero filings in
that window is silently skipped, so the email body only contains stocks that
actually had something happen recently.

Reuses everything from send_email.py / generate_html.py:
  * lookup_company / fetch_disclosures_via_url (with thread pool + cache)
  * build_email_html for the HTML body
  * send_html_email for the 163/Gmail SMTP send

Typical usage:
  - Run daily via cron / GitHub Actions with DAYS_BACK=1 (yesterday's filings)
  - Run weekly with DAYS_BACK=7 for a weekend recap
"""

import sys
from datetime import datetime, timedelta

from send_email import build_email_html, send_html_email
from tickers_config import load_tickers


# ---------------------------- Config ----------------------------
# How many days to look back from today.
DAYS_BACK = 7


def _fmt_hkex_date(d):
    """Format a date as 'DD/MM/YYYY' for HKEX NSAllFormList URLs."""
    return d.strftime("%d/%m/%Y")


def main():
    # Allow overriding DAYS_BACK from the CLI: `python3 send_latest_email.py 3`
    days_back = DAYS_BACK
    if len(sys.argv) >= 2:
        try:
            days_back = int(sys.argv[1])
        except ValueError:
            print(f"[warn] invalid days_back arg {sys.argv[1]!r}, using {DAYS_BACK}")
    if days_back < 0:
        raise SystemExit("[error] days_back must be >= 0")

    today = datetime.now().date()
    start = today - timedelta(days=days_back)
    end = today
    start_s = _fmt_hkex_date(start)
    end_s = _fmt_hkex_date(end)

    tickers = load_tickers()
    print(f"HKEX 最新披露 window: {start_s} → {end_s}  ({days_back} day(s) back)")
    print(f"Scanning {len(tickers)} tickers...")

    html_body = build_email_html(tickers, start_s, end_s)

    # Subject line includes the window so daily emails are distinguishable
    # in the inbox without opening them.
    if days_back == 1:
        subject = f"HKEX 最新披露 — {start.isoformat()}"
    else:
        subject = f"HKEX 最新披露 — {start.isoformat()} 至 {end.isoformat()}"

    send_html_email(html_body, subject)


if __name__ == "__main__":
    main()
