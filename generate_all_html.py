"""
Generate HKEX DI disclosure HTML report without sending email.

Based on send_test_email.py — fetches HKEX Disclosure of Interests data
for the configured tickers and writes the result to an HTML file.
"""

import os
import re
import json
import time
import argparse
import threading
import requests
from bs4 import BeautifulSoup
import pandas as pd
from datetime import datetime, timedelta
from urllib.parse import urlparse, parse_qs
from concurrent.futures import ThreadPoolExecutor, as_completed

from project_config import OUTPUT_DIR, ROOT


# ------------------------------------------------------------------
# lookup_company disk cache
# ------------------------------------------------------------------
# sid / cid / corpn for a given stock code almost never change — HKEX's
# internal ids are stable across years. For a batch of 2000+ tickers this
# cache turns ~2000 NSSrchCorpList requests into one .json read on disk.
#
# Delete data/company_lookup.json to force a full refresh (e.g. when a
# multi-class restructuring happens).

_LOOKUP_CACHE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "data", "company_lookup.json"
)
_lookup_cache = None            # lazily loaded dict
_lookup_cache_lock = threading.Lock()
_lookup_cache_dirty = False     # flipped whenever a new entry is added


def _load_lookup_cache():
    """Load (once) the on-disk lookup cache into the module-level dict."""
    global _lookup_cache
    if _lookup_cache is not None:
        return _lookup_cache
    with _lookup_cache_lock:
        if _lookup_cache is not None:
            return _lookup_cache
        try:
            with open(_LOOKUP_CACHE_FILE, "r", encoding="utf-8") as f:
                _lookup_cache = json.load(f)
        except Exception:
            _lookup_cache = {}
    return _lookup_cache


def save_lookup_cache():
    """Persist the in-memory cache to disk. No-op when unchanged."""
    global _lookup_cache_dirty
    if _lookup_cache is None or not _lookup_cache_dirty:
        return
    with _lookup_cache_lock:
        try:
            os.makedirs(os.path.dirname(_LOOKUP_CACHE_FILE), exist_ok=True)
            tmp_path = _LOOKUP_CACHE_FILE + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(_lookup_cache, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, _LOOKUP_CACHE_FILE)
            _lookup_cache_dirty = False
        except Exception as e:
            print(f"[warn] failed to save lookup cache: {e}")


def _http_get(url, retries=3, backoff=1.5, timeout=20):
    """GET with exponential backoff for transient errors.

    Retries on connection errors, timeouts, and transient HTTP status codes
    (429 / 5xx). Returns the successful Response; re-raises the last
    exception if all attempts fail.
    """
    last_exc = None
    for attempt in range(retries):
        try:
            resp = requests.get(url, timeout=timeout)
            if resp.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(
                    f"HKEX returned HTTP {resp.status_code}", response=resp
                )
            resp.raise_for_status()
            return resp
        except (requests.RequestException, ConnectionError) as e:
            last_exc = e
            if attempt < retries - 1:
                time.sleep(backoff ** attempt)
    raise last_exc


# ------------------------------------------------------------------
# HKEX reason code -> (display_text, kind) static map
# ------------------------------------------------------------------
# kind is one of:
#   "buy"     -> red  (real on/off-exchange acquisition for cash)
#   "sell"    -> green (real on/off-exchange disposal)
#   "neutral" -> no colour (grants, derivatives, director role changes, etc.)
#
# Unknown codes fall back to showing the raw code text with kind="neutral".
REASON_MAP = {
    # ---- Real buys ----
    "1101": ("你買入了股份", "buy"),

    # ---- Real sells ----
    "1201": ("你完成出售股份", "sell"),

    # ---- Other known codes (neutral) ----
    "1113": ("任何其他事件", "neutral"),
    "1316": ("股份權益性質改變", "neutral"),
    "1705": ("成為董事/最高行政人員", "neutral"),
    "1706": ("不再是董事/最高行政人員", "neutral"),
    "1711": ("權益性質變動", "neutral"),
    "11031": ("成為股本衍生工具的持有人", "neutral"),
}


def lookup_company(stock_code):
    """Look up all share-class variants for a given stock code.

    Hits NSSrchCorpList.aspx directly and scrapes every NSAllFormList anchor.
    Multi-class stocks (e.g. H-share + 内資股, like 09633 農夫山泉) expose
    separate ``cid`` values under the same ``sid``, each with its own
    ``corpn`` suffix. We return one variant per unique (sid, cid) pair so
    the caller can fetch all of them and merge the results.

    Args:
        stock_code (str): HK stock code, e.g. "2020" or "09633".

    Returns:
        list[dict]: ordered variants. Each dict has:
            - "sid"   (str): HKEX internal system ID
            - "cid"   (str): share class id ("0" for single-class stocks,
                              "2" / "4" for H-share / 内資股, etc.)
            - "corpn" (str): URL-param-ready company name (spaces -> "+")

    Raises:
        ValueError: if no variant could be resolved.
    """
    from urllib.parse import unquote

    # Check disk cache first. Values are stable across years so we don't
    # bother with TTLs — users can delete data/company_lookup.json to force
    # a full refresh.
    cache = _load_lookup_cache()
    cache_key = str(stock_code)
    if cache_key in cache:
        return cache[cache_key]

    url = (
        "https://di.hkex.com.hk/di/NSSrchCorpList.aspx"
        f"?sa1=cl&scsd=01/01/2024&sced=31/12/2025&sc={stock_code}"
        "&src=MAIN&lang=ZH&g_lang=zh-HK"
    )
    resp = _http_get(url)

    anchor_re = re.compile(r"NSAllFormList\.aspx\?[^\"'>]+", re.IGNORECASE)
    sid_re = re.compile(r"[?&]sid=(\d+)")
    cid_re = re.compile(r"[?&]cid=(\d+)")
    corpn_re = re.compile(r"[?&]corpn=([^&\"'>]+)")

    variants = []
    seen = set()
    for anchor in anchor_re.findall(resp.text):
        sid_m = sid_re.search(anchor)
        if not sid_m:
            continue
        sid = sid_m.group(1)
        cid_m = cid_re.search(anchor)
        cid = cid_m.group(1) if cid_m else "0"

        key = (sid, cid)
        if key in seen:
            continue
        seen.add(key)

        corpn = ""
        corpn_m = corpn_re.search(anchor)
        if corpn_m:
            try:
                corpn = unquote(corpn_m.group(1))
            except Exception:
                corpn = corpn_m.group(1)
        if not corpn:
            corpn = f"Stock+{stock_code}"

        variants.append({
            "sid": sid,
            "cid": cid,
            "corpn": corpn.replace(" ", "+"),
        })

    # No variants is a legitimate outcome for delisted / suspended codes or
    # codes that have never filed a DI notice since the 2017-07-03 cutoff.
    # Return an empty list so callers can skip without special-casing an
    # exception; they still have the stock_code and can log it.
    #
    # Note: we cache the empty list too — for a universe of 2000+ codes,
    # roughly 10-15% legitimately have zero filings and re-querying them on
    # every run defeats the whole point of caching.
    with _lookup_cache_lock:
        global _lookup_cache_dirty
        cache[cache_key] = variants
        _lookup_cache_dirty = True
    return variants


def fetch_disclosures_via_url(hkex_sid, stock_code, company_name, start_date, end_date, cid="0"):
    """
    Fetch disclosures from the HKEX DI website using the structured URL.

    Args:
        hkex_sid (str): HKEX internal system ID for the company.
        stock_code (str): The stock code to search for.
        company_name (str): URL-encoded company name (spaces replaced by '+').
        start_date (str): Start date in 'DD/MM/YYYY' format.
        end_date (str): End date in 'DD/MM/YYYY' format.
        cid (str): Share class id (0 for single-class stocks; 2/4 for H-share
            vs 内資股 on multi-class listings like 09633). Defaults to "0".

    Returns:
        tuple[pd.DataFrame, pd.DataFrame]: (main_df, debenture_df)
    """
    url = (
        f"https://di.hkex.com.hk/di/NSAllFormList.aspx?sa2=an&sid={hkex_sid}&corpn={company_name}"
        f"&sd={start_date}&ed={end_date}&cid={cid}&sa1=cl&scsd={start_date.replace('/', '%2f')}"
        f"&sced={end_date.replace('/', '%2f')}&sc={stock_code}&src=MAIN&lang=ZH&g_lang=zh&"
    )

    response = _http_get(url)

    soup = BeautifulSoup(response.content, 'html.parser')

    main_table = []
    debenture_details = []
    table = soup.find('table', {'id': 'grdPaging'})
    if table:
        rows = table.find_all('tr')[1:]  # Skip header row
        for row in rows:
            cols = row.find_all('td')
            # HKEX occasionally renders a placeholder/padding row inside the
            # results table even when the query returned zero records. These
            # rows have an empty serial number (cols[0]) but may still have a
            # name in cols[1] — skip them so they don't pollute the output.
            if len(cols) < 10 or not cols[0].text.strip():
                continue
            # Extract the form link from the first cell's anchor if present.
            # The raw href inherits the listing page's query params (sid, corpn,
            # sd, ed, ...). We only care about the form page + fn, so strip the
            # rest and rebuild a clean URL.
            serial_text = cols[0].text.strip()
            serial_link_tag = cols[0].find('a')
            serial_url = ""
            if serial_link_tag and serial_link_tag.get('href'):
                raw_href = serial_link_tag['href'].strip()
                if raw_href.startswith("http"):
                    parsed = urlparse(raw_href)
                else:
                    parsed = urlparse(f"https://di.hkex.com.hk/di/{raw_href.lstrip('/')}")
                form_path = parsed.path.rsplit("/", 1)[-1]  # e.g. NSForm3A.aspx
                fn = (parse_qs(parsed.query).get("fn", [serial_text]) or [serial_text])[0]
                serial_url = f"https://di.hkex.com.hk/di/{form_path}?fn={fn}&lang=ZH&g_lang=zh-HK"

            main_table.append({
                '表格序號': serial_text,
                '表格序號URL': serial_url,
                '大股東/董事/最高行政人員名稱': cols[1].text.strip(),
                '作出披露的原因': cols[2].text.strip(),
                '買入/賣出或涉及的股份數目': cols[3].text.strip(),
                '每股的平均價': cols[4].text.strip(),
                '持有權益的股份數目(請參閱上述*註解)': cols[5].text.strip(),
                '佔已發行的有投票權股份百分比(%)': cols[6].text.strip(),
                '有關事件的日期(日/月/年)': cols[7].text.strip(),
                '相關法團股份權益': cols[8].text.strip(),
                '債權證權益': cols[9].text.strip()
            })

            # If 'Interests in Debentures' is 'Yes', fetch the debenture details
            if cols[9].text.strip().lower() == 'yes':
                link_tag = cols[9].find('a')
                if link_tag and link_tag.get('href'):
                    link = link_tag['href']
                    if not link.startswith("http"):
                        link = f"https://di.hkex.com.hk/di/{link}"

                    debenture_response = _http_get(link)
                    debenture_soup = BeautifulSoup(debenture_response.content, 'html.parser')

                    debenture_table = debenture_soup.find('table', {'id': 'grdPaging'})
                    if debenture_table:
                        debenture_rows = debenture_table.find_all('tr')[1:]
                        for debenture_row in debenture_rows:
                            debenture_cols = debenture_row.find_all('td')
                            debenture_details.append({
                                '表格序號': debenture_cols[0].text.strip(),
                                '上市法團/相關法團名稱': debenture_cols[1].text.strip(),
                                '買入/賣出或涉及的債權證數額': debenture_cols[2].text.strip(),
                                '作出披露的原因': debenture_cols[3].text.strip(),
                                '每單位的平均價': debenture_cols[4].text.strip(),
                                '有關事件的日期(日/月/年)': debenture_cols[5].text.strip()
                            })

    main_df = pd.DataFrame(main_table)
    debenture_df = pd.DataFrame(debenture_details)

    return main_df, debenture_df


def format_dataframe_as_html(df):
    """Convert a Pandas DataFrame to an HTML table styled like HKEX DI."""
    if df.empty:
        return "<p class='empty'>沒有資料。</p>"
    # Hide internal helper columns (e.g. captured href URL) from the raw view.
    display_df = df.drop(columns=[c for c in ['表格序號URL'] if c in df.columns])
    return display_df.to_html(index=False, escape=False, classes='hkex-table', border=0)


# ----------------------------- Digest helpers -----------------------------

def _parse_number_with_suffix(s):
    """Parse '3,170,000(L)' -> (3170000.0, '(L)'). Returns (None, '') if empty."""
    if s is None:
        return None, ""
    s = str(s).strip()
    if not s:
        return None, ""
    m = re.match(r"([\-\d,\.]+)\s*(\([LS]\))?", s)
    if not m:
        return None, ""
    num_str = m.group(1).replace(",", "").strip()
    suffix = m.group(2) or ""
    try:
        return float(num_str), suffix
    except ValueError:
        return None, suffix


def _parse_price(s):
    """Parse 'HKD 75.2450' -> 75.245. Returns None if empty."""
    if not s:
        return None
    m = re.search(r"([\d,]+\.?\d*)", str(s))
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def _format_cn_num(n, unit=""):
    """Format 1482676400 -> '14.83亿', 3170000 -> '317.00万'."""
    if n is None:
        return ""
    sign = "-" if n < 0 else ""
    n = abs(n)
    if n >= 1e8:
        return f"{sign}{n/1e8:.2f}亿{unit}"
    if n >= 1e4:
        return f"{sign}{n/1e4:.2f}万{unit}"
    return f"{sign}{n:,.0f}{unit}"


def _parse_date(s):
    """Parse '31/03/2026' -> '2026-03-31'."""
    if not s:
        return ""
    parts = str(s).strip().split("/")
    if len(parts) == 3:
        d, m, y = parts
        return f"{y}-{m.zfill(2)}-{d.zfill(2)}"
    return s


def _build_form_url(serial):
    """Fallback: infer HKEX form URL from serial prefix.

    DA* = Director/CEO disclosure  -> NSForm3A.aspx
    CS* = Corporate substantial shareholder -> NSForm1.aspx
    """
    if not serial:
        return ""
    serial = serial.strip()
    prefix = serial[:2].upper()
    if prefix == "DA":
        form = "NSForm3A"
    elif prefix == "CS":
        form = "NSForm1"
    else:
        form = "NSForm1"
    return f"https://di.hkex.com.hk/di/{form}.aspx?fn={serial}&lang=ZH&g_lang=zh-HK"


def _reason_to_text(reason_raw):
    """Return (display_text, kind) for the reason column via REASON_MAP.

    Looks up the 4-digit code portion of ``reason_raw`` (e.g. "1101(L)") in
    REASON_MAP. Unknown codes fall back to the raw text with kind="neutral".
    """
    raw = (str(reason_raw).strip() if reason_raw is not None else "")
    if not raw:
        return "", "neutral"

    m = re.match(r"(\d+)", raw)
    if m:
        code = m.group(1)
        if code in REASON_MAP:
            return REASON_MAP[code]

    return raw, "neutral"


def build_digest_rows(main_df):
    """Build digest rows sorted by date desc. Each HKEX filing is shown as-is."""
    if main_df is None or main_df.empty:
        return []

    rows = []
    for _, r in main_df.iterrows():
        reason_code = (r.get('作出披露的原因', '') or '').strip()
        qty, qty_suffix = _parse_number_with_suffix(r.get('買入/賣出或涉及的股份數目', ''))
        price = _parse_price(r.get('每股的平均價', ''))
        held, held_suffix = _parse_number_with_suffix(r.get('持有權益的股份數目(請參閱上述*註解)', ''))
        pct, pct_suffix = _parse_number_with_suffix(r.get('佔已發行的有投票權股份百分比(%)', ''))
        reason_text, reason_kind = _reason_to_text(reason_code)
        date_iso = _parse_date(r.get('有關事件的日期(日/月/年)', ''))
        name = (r.get('大股東/董事/最高行政人員名稱', '') or '').strip()
        serial = (r.get('表格序號', '') or '').strip()
        serial_url = (r.get('表格序號URL', '') or '').strip() or _build_form_url(serial)
        amount = (qty * price) if (qty is not None and price is not None) else None

        rows.append({
            "date": date_iso,
            "name": name,
            "reason_text": reason_text,
            "reason_kind": reason_kind,
            "reason_code": reason_code,
            "qty": qty, "qty_suffix": qty_suffix,
            "price": price,
            "amount": amount,
            "held": held, "held_suffix": held_suffix,
            "pct": pct, "pct_suffix": pct_suffix,
            "serial": serial,
            "serial_url": serial_url,
            "dup_of": None,
        })

    # Sort by date desc, then serial desc (so most recent rows first).
    rows.sort(key=lambda r: (r["date"] or "", r["serial"] or ""), reverse=True)

    _mark_duplicates(rows)
    return rows


def _mark_duplicates(rows):
    """Mark rows that look like chain-disclosure duplicates of another row.

    Rule: two rows are considered duplicates when all of the following match
    (with a small tolerance on the size fields, since HKEX sometimes rounds
    slightly differently across layers of a holding chain):

        * 有關事件的日期 (date)             — exact
        * 買入/賣出或涉及的股份數目 (qty)    — exact (None matches None)
        * 每股的平均價 (price)              — exact (None matches None)
        * 作出披露的原因 原始代碼           — exact
        * 持有權益的股份數目 (held)         — within 0.1% of cluster primary
        * 佔已發行的有投票權股份百分比 (pct) — within 0.05 percentage points

    qty/price are allowed to be None so that 1113 / 1213 chain filings (which
    often have no transaction qty or price) can still be clustered when their
    holding-level fields line up.

    Within a cluster of matching rows, the entry with the shortest name wins
    (natural persons are typically shorter than their corporate vehicles);
    every other row gets ``dup_of`` set to the primary's name.
    """
    HELD_TOL_REL = 0.001   # 0.1 %
    PCT_TOL_ABS = 0.05     # percentage points

    def _close(a, b, rel, abs_):
        if a is None or b is None:
            return a == b
        if abs(a - b) <= abs_:
            return True
        return abs(a - b) <= rel * max(abs(a), abs(b), 1.0)

    groups = {}
    for r in rows:
        key = (r["date"], r["qty"], r["price"], r["reason_code"])
        groups.setdefault(key, []).append(r)

    for group in groups.values():
        if len(group) <= 1:
            continue

        # Cluster by approximate (held, pct) match.
        clusters = []
        for row in group:
            placed = False
            for cluster in clusters:
                primary = cluster[0]
                held_ok = _close(row["held"], primary["held"], HELD_TOL_REL, 0.0)
                pct_ok = _close(row["pct"], primary["pct"], 0.0, PCT_TOL_ABS)
                if held_ok and pct_ok:
                    cluster.append(row)
                    placed = True
                    break
            if not placed:
                clusters.append([row])

        for cluster in clusters:
            if len(cluster) <= 1:
                continue
            # Shortest name wins — natural persons beat corporate vehicles.
            cluster.sort(key=lambda r: len(r["name"]))
            primary = cluster[0]
            for dup in cluster[1:]:
                dup["dup_of"] = primary["name"]


def render_digest_table(rows):
    """Render the digest rows as an HTML table matching the screenshot layout."""
    if not rows:
        return "<p class='empty'>沒有資料。</p>"

    def _strike(content, dup):
        """Wrap cell content in <s> when the row is a duplicate."""
        return f"<s>{content}</s>" if dup else content

    headers = [
        "#", "日期", "股東名稱", "披露原因", "原始代碼",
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


# --------------------------- Parallel ticker pipeline ---------------------------

def process_ticker(ticker, start_date, end_date):
    """Fetch + build digest HTML for a single ticker.

    Designed to be called from a ThreadPoolExecutor worker. All exceptions
    are caught and converted to a ``status`` string so the main thread can
    build a summary without losing the whole batch to one failure.

    Returns:
        dict with keys:
          stock_code (str), display_name (str|None),
          digest_html (str|None), status (str)
        status is one of:
          'ok'        -> render digest_html in the final report
          'empty'     -> ticker exists but has no rows in the date range
          'no_data'   -> HKEX returned no variants at all (delisted/invalid)
          'error:...' -> unexpected exception (message after the colon)
    """
    # Accept either a bare stock code string or an override dict.
    if isinstance(ticker, str):
        stock_code = ticker
        override_sid = ""
        override_name = ""
        override_cid = None
    else:
        stock_code = ticker["stock_code"]
        override_sid = ticker.get("hkex_sid") or ""
        override_name = ticker.get("company_name") or ""
        override_cid = ticker.get("cid")

    try:
        if override_sid:
            variants = [{
                "sid": override_sid,
                "cid": str(override_cid) if override_cid is not None else "0",
                "corpn": override_name or f"Stock+{stock_code}",
            }]
        else:
            variants = lookup_company(stock_code)

        if not variants:
            return {"stock_code": stock_code, "display_name": None,
                    "digest_html": None, "digest_rows": [],
                    "status": "no_data"}

        merged_frames = []
        for v in variants:
            main_df, _debenture_df = fetch_disclosures_via_url(
                v["sid"], stock_code, v["corpn"], start_date, end_date, cid=v["cid"],
            )
            if main_df is not None and not main_df.empty:
                merged_frames.append(main_df)

        combined_df = (
            pd.concat(merged_frames, ignore_index=True)
            if merged_frames else pd.DataFrame()
        )
        if combined_df.empty:
            return {"stock_code": stock_code, "display_name": None,
                    "digest_html": None, "digest_rows": [],
                    "status": "empty"}

        digest_rows = build_digest_rows(combined_df)
        digest_html = render_digest_table(digest_rows)

        display_name = (override_name or variants[0]["corpn"]).replace('+', ' ')
        display_name = re.sub(r"\s*-\s*[^-]+$", "", display_name).strip()

        return {"stock_code": stock_code, "display_name": display_name,
                "digest_html": digest_html, "digest_rows": digest_rows,
                "status": "ok"}
    except Exception as e:
        return {"stock_code": stock_code, "display_name": None,
                "digest_html": None, "digest_rows": [],
                "status": f"error:{type(e).__name__}:{e}"}


def fetch_digest_entries(tickers, start_date, end_date, max_workers=20, progress_every=50):
    """Run process_ticker() concurrently across a ticker list.

    Args:
        tickers: list of stock codes (str) or override dicts.
        start_date / end_date: 'DD/MM/YYYY' range passed to fetcher.
        max_workers: thread pool size. HKEX tolerates ~20 concurrent clients
            comfortably; raise or lower based on observed errors.
        progress_every: print a progress line every N completed tickers.

    Returns:
        list[dict] in the SAME ORDER as the input ``tickers``, each with the
        same fields as process_ticker()'s return value.
    """
    total = len(tickers)
    results = [None] * total

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_to_idx = {
            pool.submit(process_ticker, t, start_date, end_date): i
            for i, t in enumerate(tickers)
        }
        done = 0
        for fut in as_completed(future_to_idx):
            idx = future_to_idx[fut]
            try:
                results[idx] = fut.result()
            except Exception as e:
                t = tickers[idx]
                sc = t if isinstance(t, str) else t.get("stock_code", "?")
                results[idx] = {
                    "stock_code": sc, "display_name": None, "digest_html": None,
                    "digest_rows": [],
                    "status": f"error:{type(e).__name__}:{e}",
                }
            done += 1
            if progress_every and (done % progress_every == 0 or done == total):
                print(f"  progress: {done}/{total}")

    # Persist any new lookup_company entries picked up during the batch.
    save_lookup_cache()
    return results


def generate_html_report(tickers, start_date, end_date, output_path):
    """
    Fetch disclosures for each ticker and write a combined HTML report to disk.

    Args:
        tickers (list[dict]): List of {hkex_sid, stock_code, company_name}.
        start_date (str): Start date in 'DD/MM/YYYY' format.
        end_date (str): End date in 'DD/MM/YYYY' format.
        output_path (str): Path to write the HTML file.
    """
    today_str = datetime.now().strftime('%d/%m/%Y')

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

    html_parts = [
        "<html>",
        "<head>",
        "<meta charset='utf-8'>",
        "<title>HKEX DI Data</title>",
        css,
        "</head>",
        "<body>",
        f"<h1>HKEX 權益披露資料 — {today_str}</h1>",
    ]

    # Run all tickers concurrently. Preserves original input order so the
    # rendered HTML sections match the order in which the user listed them.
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
            html_parts.append(
                f"<h2>{entry['display_name']}(股份代號：{sc})</h2>"
            )
            html_parts.append(entry["digest_html"])
        elif status.startswith("error:"):
            errored.append((sc, status[len("error:"):]))
            skipped.append(sc)
        else:  # 'no_data' or 'empty'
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

    html_parts.append("</body></html>")
    html_content = "\n".join(html_parts)

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    print(f"HTML report written to {output_path}")

    # ---- Generate buy-only and sell-only reports ----
    for kind, label in [("buy", "買入"), ("sell", "賣出")]:
        kind_parts = [
            "<html>",
            "<head>",
            "<meta charset='utf-8'>",
            f"<title>HKEX DI — {label}</title>",
            css,
            "</head>",
            "<body>",
            f"<h1>HKEX 權益披露資料 — {label} — {today_str}</h1>",
        ]
        has_content = False
        for entry in entries:
            if entry["status"] != "ok":
                continue
            filtered_rows = [
                r for r in entry.get("digest_rows", [])
                if r["reason_kind"] == kind
            ]
            if not filtered_rows:
                continue
            has_content = True
            sc = entry["stock_code"]
            kind_parts.append(
                f"<h2>{entry['display_name']}(股份代號：{sc})</h2>"
            )
            kind_parts.append(render_digest_table(filtered_rows))

        if not has_content:
            kind_parts.append(f"<p class='empty'>沒有{label}記錄。</p>")

        kind_parts.append("</body></html>")

        base, ext = os.path.splitext(output_path)
        kind_path = f"{base}_{kind}{ext}"
        with open(kind_path, "w", encoding="utf-8") as f:
            f.write("\n".join(kind_parts))
        print(f"  {label} report written to {kind_path}")


def _parse_hkex_date(value):
    """Parse HKEX date arg in DD/MM/YYYY format."""
    try:
        return datetime.strptime(value, "%d/%m/%Y").date()
    except ValueError as e:
        raise argparse.ArgumentTypeError(
            f"invalid date {value!r}, expected DD/MM/YYYY"
        ) from e


def _positive_int(value):
    """argparse type for non-negative integer."""
    try:
        n = int(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"invalid integer {value!r}") from e
    if n < 0:
        raise argparse.ArgumentTypeError("days must be >= 0")
    return n


def _build_arg_parser():
    p = argparse.ArgumentParser(
        description="Generate HKEX DI HTML report (fixed range or rolling window)."
    )
    p.add_argument(
        "--days",
        type=_positive_int,
        help="Rolling window days ending at --end/today. Overrides --start when supplied.",
    )
    p.add_argument(
        "--start",
        type=_parse_hkex_date,
        help="Start date in DD/MM/YYYY. Default: 01/01/current-year.",
    )
    p.add_argument(
        "--end",
        type=_parse_hkex_date,
        help="End date in DD/MM/YYYY. Default: today.",
    )
    p.add_argument(
        "-o",
        "--output",
        help="Output HTML path. Default: OUTPUT_DIR/hkex_di_<start>_to_<end>.html",
    )
    p.add_argument(
        "tickers",
        nargs="*",
        help="HK stock codes to include. Default: load from all_tickers.txt.",
    )
    return p


if __name__ == "__main__":
    # Ticker universe defaults to all_tickers.txt for the "all market" script.
    from tickers_config import load_tickers
    from datetime import date

    ALL_TICKERS_FILE = ROOT / "all_tickers.txt"

    args = _build_arg_parser().parse_args()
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
        tickers = load_tickers(ALL_TICKERS_FILE)

    end = args.end or date.today()
    if args.days is not None:
        start = end - timedelta(days=args.days)
    else:
        start = args.start or date(end.year, 1, 1)

    if start > end:
        raise SystemExit("[error] start date cannot be later than end date")

    start_date = start.strftime("%d/%m/%Y")
    end_date = end.strftime("%d/%m/%Y")

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    output_path = args.output or os.path.join(
        OUTPUT_DIR, f"hkex_di_{start.strftime('%Y%m%d')}_to_{end.strftime('%Y%m%d')}.html"
    )

    generate_html_report(tickers, start_date, end_date, output_path)
