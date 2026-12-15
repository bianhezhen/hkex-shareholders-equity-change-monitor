"""
Generate an HKEX DI HTML report for the whole market via date-based search.

Uses HKEX "search by event date - all listed securities" endpoint:
  NSAllFormDateList.aspx?sa1=da&scsd=<start>&sced=<end>&src=MAIN&lang=ZH&g_lang=zh-HK

Typical usage:
  python3 generate_all_html.py
  python3 generate_all_html.py --days 7
  python3 generate_all_html.py --start 14/03/2026 --end 14/04/2026
  python3 generate_all_html.py -o /tmp/hkex_all.html
"""

from __future__ import annotations

import argparse
import os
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


def _pick_index(headers: list[str], candidates: list[str], default: int | None = None) -> int | None:
    for c in candidates:
        for i, h in enumerate(headers):
            if c in h:
                return i
    return default


def _parse_all_market_table(html: str) -> pd.DataFrame:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", {"id": "grdPaging"})
    if not table:
        return pd.DataFrame()

    trs = table.find_all("tr")
    if len(trs) <= 1:
        return pd.DataFrame()

    header_cells = trs[0].find_all(["th", "td"])
    headers = [c.get_text(strip=True) for c in header_cells]

    idx_serial = _pick_index(headers, ["表格序號"], 0)
    idx_listed_corp = _pick_index(headers, ["上市法團名稱", "上市法團", "上市公司名稱"])
    idx_person = _pick_index(headers, ["大股東", "董事", "最高行政人員", "披露權益人"], 1)
    idx_reason = _pick_index(headers, ["作出披露的原因"], 2)
    idx_qty = _pick_index(headers, ["買入/賣出或涉及的股份數目"], 3)
    idx_price = _pick_index(headers, ["每股的平均價", "每單位的平均價"], 4)
    idx_held = _pick_index(headers, ["持有權益的股份數目"], 5)
    idx_pct = _pick_index(headers, ["佔已發行的有投票權股份百分比"], 6)
    idx_event_date = _pick_index(headers, ["有關事件的日期", "有關事件日期"], 7)
    idx_rel_corp = _pick_index(headers, ["相關法團股份權益"], 8)
    idx_debenture = _pick_index(headers, ["債權證權益"], 9)

    rows = []
    for tr in trs[1:]:
        tds = tr.find_all("td")
        if not tds:
            continue

        def get_col(i: int | None) -> str:
            if i is None or i >= len(tds):
                return ""
            return tds[i].get_text(strip=True)

        serial_text = get_col(idx_serial)
        if not serial_text:
            continue

        serial_url = ""
        if idx_serial is not None and idx_serial < len(tds):
            a = tds[idx_serial].find("a")
            if a and a.get("href"):
                raw_href = a["href"].strip()
                if raw_href.startswith("http"):
                    parsed = urlparse(raw_href)
                else:
                    parsed = urlparse(f"https://di.hkex.com.hk/di/{raw_href.lstrip('/')}")
                form_path = parsed.path.rsplit("/", 1)[-1]
                fn = (parse_qs(parsed.query).get("fn", [serial_text]) or [serial_text])[0]
                serial_url = f"https://di.hkex.com.hk/di/{form_path}?fn={fn}&lang=ZH&g_lang=zh-HK"

        rows.append(
            {
                "表格序號": serial_text,
                "表格序號URL": serial_url,
                "上市法團名稱": get_col(idx_listed_corp),
                "大股東/董事/最高行政人員名稱": get_col(idx_person),
                "作出披露的原因": get_col(idx_reason),
                "買入/賣出或涉及的股份數目": get_col(idx_qty),
                "每股的平均價": get_col(idx_price),
                "持有權益的股份數目(請參閱上述*註解)": get_col(idx_held),
                "佔已發行的有投票權股份百分比(%)": get_col(idx_pct),
                "有關事件的日期(日/月/年)": get_col(idx_event_date),
                "相關法團股份權益": get_col(idx_rel_corp),
                "債權證權益": get_col(idx_debenture),
            }
        )

    return pd.DataFrame(rows)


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

    resp = _http_get(url)
    main_df = _parse_all_market_table(resp.text)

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
