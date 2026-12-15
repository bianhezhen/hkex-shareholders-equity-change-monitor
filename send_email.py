"""
Fetch HKEX DI disclosures, build the styled HTML report (digest + raw tables),
and send it via email.

Reuses the parsing / rendering helpers from generate_html.py, and reuses the
SMTP configuration pattern from send_test_email.py.
"""

import argparse
import smtplib
from email.message import EmailMessage
from datetime import date, datetime, timedelta

import time
from email_config import (
    EMAIL_RECEIVERS,
    EMAIL_SENDER,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_SERVER,
    validate_email_config,
)
from generate_html import fetch_digest_entries
from tickers_config import load_tickers


# ---------------------------- Shared CSS (inlined) ----------------------------
# Kept here (not imported) so the email is self-contained. Must stay in sync
# with generate_html.py's CSS block.
REPORT_CSS = """
<style>
  body {
    font-family: "PingFang TC", "Microsoft JhengHei", "Helvetica Neue", Arial, sans-serif;
    background: #f5f6f8;
    color: #222;
    margin: 24px;
    font-size: 13px;
  }
  h1 { font-size: 20px; margin-bottom: 4px; }
  h2 { font-size: 16px; margin-top: 28px; color: #1a365d; }
  h3 { font-size: 14px; margin-top: 16px; color: #444; }
  .hkex-table {
    border-collapse: collapse;
    width: 100%;
    background: #ffffff;
    box-shadow: 0 1px 3px rgba(0,0,0,0.08);
    border: 1px solid #d0d4da;
  }
  .hkex-table thead th {
    background: #e5e8ec;
    color: #1a1a1a;
    font-weight: 600;
    text-align: left;
    padding: 10px 12px;
    border-bottom: 1px solid #c5c9d0;
    vertical-align: top;
    white-space: normal;
  }
  .hkex-table tbody td {
    padding: 8px 12px;
    border-bottom: 1px solid #e6e8ec;
    vertical-align: top;
    white-space: nowrap;
  }
  .hkex-table tbody tr:nth-child(even) td { background: #fafbfc; }
  .hkex-table tbody tr:hover td { background: #eef4fb; }
  .empty { color: #888; font-style: italic; }

  /* ---- Digest (summary) table ---- */
  .digest-table {
    border-collapse: collapse;
    width: 100%;
    background: #ffffff;
    box-shadow: 0 1px 3px rgba(0,0,0,0.08);
    border: 1px solid #d0d4da;
    margin-bottom: 20px;
    font-size: 13px;
  }
  .digest-table thead th {
    background: #e5e8ec;
    color: #1a1a1a;
    font-weight: 600;
    padding: 10px 12px;
    text-align: center;
    border-bottom: 1px solid #c5c9d0;
    white-space: nowrap;
  }
  .digest-table tbody td {
    padding: 8px 12px;
    border-bottom: 1px solid #e6e8ec;
    text-align: center;
    vertical-align: middle;
    white-space: nowrap;
  }
  .digest-table tbody tr:nth-child(even) td { background: #fafbfc; }
  .digest-table tbody tr:hover td { background: #eef4fb; }
  .digest-table td.idx { color: #6b7280; width: 36px; }
  .digest-table td.name { text-align: center; font-weight: 500; }
  .digest-table td.num { text-align: right; font-variant-numeric: tabular-nums; }
  .digest-table td.reason {
    text-align: left;
    white-space: normal;
    max-width: 340px;
    line-height: 1.45;
  }
  .digest-table td.code {
    font-family: "SFMono-Regular", Menlo, Consolas, monospace;
    color: #6b7280;
    font-size: 12px;
  }
  .digest-table td.serial a { color: #2563eb; text-decoration: none; }
  .digest-table td.serial a:hover { text-decoration: underline; }

  .digest-table .reason-text.buy  { color: #d0021b; font-weight: 500; }
  .digest-table .reason-text.sell { color: #17a672; font-weight: 500; }
  .digest-table .amount.buy  { color: #d0021b; }
  .digest-table .amount.sell { color: #17a672; }

  /* Duplicate rows: whole row dimmed + strike-through via <s>,
     except the "(和【X】重複)" note which stays readable. */
  .digest-table tr.dup td { color: #a0a4ab; }
  .digest-table tr.dup s  { text-decoration: line-through; }
  .digest-table tr.dup .reason-text.buy,
  .digest-table tr.dup .reason-text.sell,
  .digest-table tr.dup .amount.buy,
  .digest-table tr.dup .amount.sell { color: #c9a0a4; }
  .digest-table .dup-note {
    color: #2563eb;
    font-size: 12px;
    margin-left: 4px;
    text-decoration: none;
    display: inline-block;
  }
</style>
"""


def build_email_html(tickers, start_date, end_date):
    """Fetch data for each ticker and return the full HTML email body."""
    today_str = datetime.now().strftime('%d/%m/%Y')

    parts = [
        "<html>",
        "<head>",
        "<meta charset='utf-8'>",
        f"<title>HKEX DI Data for {today_str}</title>",
        REPORT_CSS,
        "</head>",
        "<body>",
        f"<h1>HKEX 權益披露資料 — {today_str}</h1>",
    ]

    # Run all tickers through the shared parallel pipeline.
    print(f"Dispatching {len(tickers)} tickers across a thread pool...")
    t0 = time.time()
    entries = fetch_digest_entries(tickers, start_date, end_date, max_workers=20)
    elapsed = time.time() - t0

    skipped = []
    errored = []
    for entry in entries:
        status = entry["status"]
        sc = entry["stock_code"]
        if status == "ok":
            parts.append(f"<h2>{entry['display_name']}(股份代號：{sc})</h2>")
            parts.append(entry["digest_html"])
        elif status.startswith("error:"):
            errored.append((sc, status[len("error:"):]))
            skipped.append(sc)
        else:
            skipped.append(sc)

    kept = len(entries) - len(skipped)
    print(
        f"Done in {elapsed:.1f}s — kept {kept}, skipped {len(skipped)} "
        f"(errors: {len(errored)})"
    )
    if errored:
        for sc, msg in errored[:10]:
            print(f"  [error] {sc}: {msg}")
        if len(errored) > 10:
            print(f"  ... and {len(errored) - 10} more errors")

    parts.append("</body></html>")
    return "\n".join(parts)


def send_html_email(html_body, subject):
    """Send the given HTML body via the configured SMTP service."""
    validate_email_config()

    msg = EmailMessage()
    msg["From"] = EMAIL_SENDER
    msg["To"] = ", ".join(EMAIL_RECEIVERS)
    msg["Subject"] = subject

    # Plain-text fallback for clients that can't render HTML.
    msg.set_content(
        "This email contains an HTML-formatted HKEX disclosure report. "
        "Please view it in an HTML-compatible email client."
    )
    msg.add_alternative(html_body, subtype="html")

    # Port 465 = implicit SSL (163, QQ, etc.); 587/25 = STARTTLS upgrade (Gmail).
    if SMTP_PORT == 465:
        with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT) as server:
            server.login(EMAIL_SENDER, SMTP_PASSWORD)
            server.send_message(msg)
    else:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(EMAIL_SENDER, SMTP_PASSWORD)
            server.send_message(msg)

    print("Email sent successfully")


def _parse_hkex_date(value):
    """argparse type: accept DD/MM/YYYY and return the original string."""
    try:
        datetime.strptime(value, "%d/%m/%Y")
    except ValueError as e:
        raise argparse.ArgumentTypeError(
            f"invalid date {value!r}, expected DD/MM/YYYY"
        ) from e
    return value


def _fmt(d):
    return d.strftime("%d/%m/%Y")


if __name__ == "__main__":
    # Ticker universe is loaded from tickers.txt (see tickers_config.py).
    # Just list stock codes there; hkex_sid / company_name are auto-resolved.
    parser = argparse.ArgumentParser(
        description="Send HKEX DI email report for a date range."
    )
    parser.add_argument("--start", type=_parse_hkex_date,
                        help="Start date DD/MM/YYYY. Default: 01/01/current-year.")
    parser.add_argument("--end", type=_parse_hkex_date,
                        help="End date DD/MM/YYYY. Default: today.")
    parser.add_argument("--days", type=int,
                        help="Rolling window days ending today. Overrides --start.")
    args = parser.parse_args()

    today = date.today()
    end_date = args.end or _fmt(today)
    if args.days is not None:
        if args.days < 0:
            raise SystemExit("--days must be >= 0")
        end_dt = datetime.strptime(end_date, "%d/%m/%Y").date()
        start_date = _fmt(end_dt - timedelta(days=args.days))
    else:
        start_date = args.start or _fmt(today.replace(month=1, day=1))

    tickers = load_tickers()
    print(f"HKEX 權益披露 window: {start_date} → {end_date}  ({len(tickers)} tickers)")

    html_body = build_email_html(tickers, start_date, end_date)

    subject = f"HKEX 權益披露資料 — {datetime.now().strftime('%d/%m/%Y')}"
    send_html_email(html_body, subject)
