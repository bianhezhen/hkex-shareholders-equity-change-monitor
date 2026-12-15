"""
Generate an HKEX DI HTML report for the whole market via date-based search.

Uses HKEX "search by event date - all listed securities" endpoint:
  NSAllFormDateList.aspx?sa1=da&scsd=<start>&sced=<end>&src=MAIN&lang=ZH&g_lang=zh-HK

Typical usage:
  python3 generate_all_html_v1.py
  python3 generate_all_html_v1.py --days 7
  python3 generate_all_html_v1.py --start 14/03/2026 --end 14/04/2026
  python3 generate_all_html_v1.py -o /tmp/hkex_all.html
"""

from __future__ import annotations

import argparse
import os
import re
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pandas as pd
from bs4 import BeautifulSoup

from generate_html import _format_cn_num, _http_get, build_digest_rows
from project_config import OUTPUT_DIR


DEFAULT_DAYS_BACK = 1


def _parse_hkex_date(value: str) -> date:
    try:
        return datetime.strptime(value, "%d/%m/%Y").date()
    except ValueError as e:
        raise argparse.ArgumentTypeError(
            f"invalid date {value!r}, expected DD/MM/YYYY"
        ) from e


def _non_negative_int(value: str) -> int:
    try:
        n = int(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"invalid integer {value!r}") from e
    if n < 0:
        raise argparse.ArgumentTypeError("days must be >= 0")
    return n


def _build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Generate HKEX DI all-market report by event-date search."
    )
    p.add_argument(
        "--days",
        type=_non_negative_int,
        default=None,
        help=(
            "Rolling window days ending at --end/today. "
            "Overrides --start when supplied. "
            f"Default (when --start is omitted): {DEFAULT_DAYS_BACK}."
        ),
    )
    p.add_argument("--start", type=_parse_hkex_date, help="Start date in DD/MM/YYYY.")
    p.add_argument(
        "--end", type=_parse_hkex_date, help="End date in DD/MM/YYYY. Default: today."
    )
    p.add_argument(
        "-o",
        "--output",
        help="Output HTML path. Default: OUTPUT_DIR/hkex_all_<start>_to_<end>.html",
    )
    return p


def _build_all_market_date_url(start_date: str, end_date: str) -> str:
    return (
        "https://di.hkex.com.hk/di/NSAllFormDateList.aspx"
        f"?sa1=da&scsd={start_date}&sced={end_date}&src=MAIN&lang=ZH&g_lang=zh-HK"
    )


# Use the same column names as generate_html.build_digest_rows.
COLUMNS = (
    "表格序號", "有關事件的日期(日/月/年)", "上市法團名稱", "大股東/董事/最高行政人員名稱",
    "作出披露的原因", "買入/賣出或涉及的股份數目", "每股的平均價",
    "持有權益的股份數目(請參閱上述*註解)", "佔已發行的有投票權股份百分比(%)",
    "相關法團股份權益", "債權證權益",
)


def _parse_all_market_table(html: str | BeautifulSoup) -> pd.DataFrame:
    soup = BeautifulSoup(html, "html.parser") if isinstance(html, str) else html
    table = soup.find("table", id="grdPaging")
    if not table or not table.find("tr"):
        raise ValueError("Missing HKEX disclosure table")
    header, *rows = table.find_all("tr")
    # HKEX uses full-width punctuation in the quantity field. Never silently
    # read a different field (e.g. the shareholder name) when the header changes.
    headers = [cell.get_text(strip=True).replace("／", "/") for cell in header.find_all(["th", "td"])]
    prefixes = ("表格序號", "有關事件", "上市法團", "大股東", "作出披露", "買入/賣出",
                "每股", "持有權益", "佔已發行", "相關法團", "債權證")
    if len(headers) != len(COLUMNS) or not all(h.startswith(p) for h, p in zip(headers, prefixes)):
        raise ValueError("Unexpected HKEX disclosure columns")

    records = []
    for row in rows:
        cells = row.find_all("td")
        if len(cells) != len(COLUMNS):
            raise ValueError("Incomplete HKEX disclosure row")
        values = [c.get_text(strip=True) for c in cells]
        if not values[0]:
            # Related-company references have no serial or event date.
            continue
        record = dict(zip(COLUMNS, values))
        link = cells[0].find("a", href=True)
        if not link:
            raise ValueError("Missing HKEX form link")
        parsed = urlparse(link["href"])
        form = parsed.path.rsplit("/", 1)[-1]
        fn = parse_qs(parsed.query).get("fn", [""])[0]
        if not re.fullmatch(r"NSForm[0-9A-Za-z]+[.]aspx", form) or not re.fullmatch(r"[0-9A-Za-z]+", fn):
            raise ValueError("Unexpected HKEX form link")
        record["表格序號URL"] = f"https://di.hkex.com.hk/di/{form}?fn={fn}&lang=ZH&g_lang=zh-HK"
        records.append(record)
    return pd.DataFrame(records, columns=[*COLUMNS, "表格序號URL"])


def fetch_market(start: date, end: date) -> pd.DataFrame:
    """Fetch every page, validating the range against raw rows before filtering."""
    first, last = start.strftime("%d/%m/%Y"), end.strftime("%d/%m/%Y")
    url = _build_all_market_date_url(first, last)
    frames = []
    seen = 0
    total = None
    while total is None or seen < total:
        response = _http_get(f"{url}&pg={len(frames) + 1}")
        soup = BeautifulSoup(response.content, "html.parser", from_encoding="utf-8")

        def label(name):
            tag = soup.find(id=name)
            return tag.get_text(strip=True) if tag else ""

        if (label("lblSCStartDate"), label("lblSCEndDate")) != (first, last):
            raise ValueError("HKEX returned a different date window")
        count = int(label("lblRecCount").replace(",", ""))
        if total is not None and count != total:
            raise ValueError("HKEX result set changed during pagination")
        total = count
        frame = _parse_all_market_table(soup)
        n = len(soup.find(id="grdPaging").find_all("tr")) - 1
        if n != min(50, total - seen):
            raise ValueError("Incomplete HKEX results page")
        if total > 50:
            numbers = re.findall(r"\d+", label("lblRecRange").replace(",", ""))
            if list(map(int, numbers)) != [seen + 1, seen + n]:
                raise ValueError("Skipped or repeated HKEX results page")
        frames.append(frame)
        seen += n

    return pd.concat(frames, ignore_index=True)


def _render_digest_table_with_listed_corp(rows: list[dict]) -> str:
    if not rows:
        return "<p class='empty'>沒有資料。</p>"

    def _strike(content: str, dup: bool) -> str:
        return f"<s>{content}</s>" if dup else content

    headers = [
        "#", "日期", "上市法團名稱", "股東名稱", "披露原因", "原始代碼",
        "改變數量", "成交均價", "金額",
        "持有權益的股份數量", "佔已發行的有投票權股份百分比", "表格序號",
    ]

    html = ["<table class='digest-table'>", "<thead><tr>"]
    for h in headers:
        html.append(f"<th>{h}</th>")
    html.append("</tr></thead><tbody>")

    for i, r in enumerate(rows, 1):
        kind = r["reason_kind"]
        dup = bool(r.get("dup_of"))
        row_class = "dup" if dup else ""

        qty_str = (
            f"{_format_cn_num(r['qty'], '股')}{r['qty_suffix']}"
            if r["qty"] is not None else ""
        )
        price_str = f"{r['price']:.2f}港幣" if r["price"] is not None else ""
        amount_str = _format_cn_num(r["amount"], "港幣") if r["amount"] is not None else ""
        held_str = (
            f"{_format_cn_num(r['held'], '股')}{r['held_suffix']}"
            if r["held"] is not None else ""
        )
        pct_str = (
            f"{r['pct']:.2f}% {r['pct_suffix']}".strip()
            if r["pct"] is not None else ""
        )

        serial_link = (
            f"<a href='{r['serial_url']}' target='_blank'>{r['serial']}</a>"
            if r["serial"] else ""
        )

        dup_note = (
            f" <span class='dup-note'>(和【{r['dup_of']}】重複)</span>"
            if dup else ""
        )

        reason_cell = (
            f"<span class='reason-text {kind}'>"
            f"{_strike(r['reason_text'], dup)}</span>{dup_note}"
        )
        amount_cell = f"<span class='amount {kind}'>{_strike(amount_str, dup)}</span>"

        html.append(f"<tr class='{row_class}'>")
        html.append(f"<td class='idx'>{i}</td>")
        html.append(f"<td>{_strike(r['date'], dup)}</td>")
        html.append(f"<td class='listed-corp'>{_strike(r.get('listed_corp', ''), dup)}</td>")
        html.append(f"<td class='name'>{_strike(r['name'], dup)}</td>")
        html.append(f"<td class='reason'>{reason_cell}</td>")
        html.append(f"<td class='code'>{_strike(r.get('reason_code', ''), dup)}</td>")
        html.append(f"<td class='num'>{_strike(qty_str, dup)}</td>")
        html.append(f"<td class='num'>{_strike(price_str, dup)}</td>")
        html.append(f"<td class='num'>{amount_cell}</td>")
        html.append(f"<td class='num'>{_strike(held_str, dup)}</td>")
        html.append(f"<td class='num'>{_strike(pct_str, dup)}</td>")
        html.append(f"<td class='serial'>{_strike(serial_link, dup)}</td>")
        html.append("</tr>")

    html.append("</tbody></table>")
    return "\n".join(html)


def _build_html(start_s: str, end_s: str, digest_html: str) -> str:
    today_str = datetime.now().strftime("%d/%m/%Y")
    css = """
    <style>
      body {
        font-family: "PingFang TC", "Microsoft JhengHei", "Helvetica Neue", Arial, sans-serif;
        background: #f5f6f8;
        color: #222;
        margin: 24px;
        font-size: 13px;
      }
      h1 { font-size: 20px; margin-bottom: 4px; }
      .meta { color: #4b5563; margin: 0 0 16px 0; }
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
      .empty { color: #888; font-style: italic; }
    </style>
    """
    return "\n".join(
        [
            "<html>",
            "<head>",
            "<meta charset='utf-8'>",
            "<title>HKEX DI All Market</title>",
            css,
            "</head>",
            "<body>",
            f"<h1>HKEX 權益披露資料（全市場）— {today_str}</h1>",
            f"<p class='meta'>有關事件日期: {start_s} - {end_s}</p>",
            digest_html,
            "</body></html>",
        ]
    )


def main() -> None:
    args = _build_arg_parser().parse_args()

    end = args.end or date.today()
    if args.days is not None:
        start = end - timedelta(days=args.days)
    elif args.start is not None:
        start = args.start
    else:
        start = end - timedelta(days=DEFAULT_DAYS_BACK)

    if start > end:
        raise SystemExit("[error] start date cannot be later than end date")

    start_s = start.strftime("%d/%m/%Y")
    end_s = end.strftime("%d/%m/%Y")
    url = _build_all_market_date_url(start_s, end_s)

    print(f"HKEX 全市场（按事件日期）window: {start_s} -> {end_s}")
    print(f"Fetching: {url}")

    main_df = fetch_market(start, end)

    print(f"Rows fetched: {len(main_df)}")
    digest_rows = build_digest_rows(main_df)
    listed_corp_by_serial: dict[str, str] = {}
    if not main_df.empty and "上市法團名稱" in main_df.columns:
        for _, row in main_df.iterrows():
            serial = (row.get("表格序號", "") or "").strip()
            corp = (row.get("上市法團名稱", "") or "").strip()
            if serial and corp and serial not in listed_corp_by_serial:
                listed_corp_by_serial[serial] = corp
    for row in digest_rows:
        row["listed_corp"] = listed_corp_by_serial.get((row.get("serial") or "").strip(), "")
    digest_html = _render_digest_table_with_listed_corp(digest_rows)
    html = _build_html(start_s, end_s, digest_html)

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    output_path = args.output or os.path.join(
        OUTPUT_DIR, f"hkex_all_{start.strftime('%Y%m%d')}_to_{end.strftime('%Y%m%d')}.html"
    )
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"HTML report written to {output_path}")


if __name__ == "__main__":
    main()
