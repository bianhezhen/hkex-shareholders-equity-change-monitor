"""Refresh the public event-date reports without consulting a private watchlist."""

import json
import re
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

from generate_all_html_v1 import fetch_market
import insights

TEMPLATE = Path(__file__).resolve().parent / "templates" / "market.html.in"
FORM_URL = re.compile(r"https://di[.]hkex[.]com[.]hk/di/NSForm[A-Za-z0-9]+[.]aspx\?fn=[A-Za-z0-9]+&lang=ZH&g_lang=zh-HK")


def months(start, end):
    current = start.replace(day=1)
    while current <= end:
        last = current.replace(day=monthrange(current.year, current.month)[1])
        yield current, min(last, end)
        current = last + timedelta(days=1)


def collect_month(first, last, today, cache):
    # Re-fetch recent event dates to pick up filings submitted after the event.
    # Revisit older months weekly for corrections. Never cache an unfinished month.
    path = cache / f"{first:%Y-%m}.json"
    older = last < today - timedelta(days=30)
    items = None
    if older and path.exists():
        stored = json.loads(path.read_text(encoding="utf-8"))
        if 0 <= (today - date.fromisoformat(stored["as_of"])).days < 7:
            items = stored["rows"]
    fetched = items is None
    if fetched:
        frame = fetch_market(first, last)
        items = []
        for row in frame.itertuples(index=False, name=None):
            serial, event, company, person, reason, quantity, price, holding, percent, _, _, link = row
            day = datetime.strptime(event, "%d/%m/%Y").date()
            items.append([day.isoformat(), company, person, reason, quantity, price, holding, percent, serial, link])
    for item in items:
        if not first <= date.fromisoformat(item[0]) <= last or not FORM_URL.fullmatch(item[-1]):
            raise ValueError("Invalid event date or disclosure URL")
    if not items and last.day >= 10:
        raise ValueError(f"Missing market data for {first:%Y-%m}")
    if older and fetched:
        path.write_text(json.dumps({"as_of": today.isoformat(), "rows": items}, ensure_ascii=False), encoding="utf-8")
    print(f"{first:%Y-%m}: {len(items):,} forms", flush=True)
    return items


def render_reports(dest, now, rows, *, coverage_start=None):
    today = now.date()
    since = today - timedelta(days=30)
    rows = sorted(rows, key=lambda r: (r[0], r[8]), reverse=True)
    if not rows or rows[0][0] < since.isoformat():
        raise ValueError("No recent disclosures. Retaining previous deployment.")
    template = TEMPLATE.read_text(encoding="utf-8")
    stamp = now.strftime("%Y-%m-%d %H:%M")
    nav = [f'<h2>按事件日期查询 · 更新于 {stamp}（香港时间）</h2>',
           '<nav class="latest" aria-label="全市场权益披露">']
    # Short workflow checks must not infer annual totals from a one-week sample.
    if coverage_start is not None:
        insights.write_insights(dest, today, rows, coverage_start)
        nav.append(insights.LINK)
    for name, label, start in (("ytd.html", "今年以来", today.replace(month=1, day=1)),
                               ("latest.html", "近 30 天", since)):
        records = [r for r in rows if start.isoformat() <= r[0] <= today.isoformat()]
        period = f"{start} → {today}"
        # Keep external text out of the HTML parser. The UI uses textContent.
        payload = json.dumps(records, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        page = template.replace("{{title}}", label).replace("{{period}}", period)
        page = page.replace("{{stamp}}", stamp).replace("{{records}}", payload)
        (dest / name).write_text(page, encoding="utf-8")
        nav.append(f'<a href="{name}"><span><strong>{label}</strong><small>{len(records):,} 份披露</small>'
                   f'</span><span class="dates">{period}</span></a>')
    return "".join(nav) + "</nav>"


def refresh(dest, now, cache):
    today = now.date()
    start = min(today.replace(month=1, day=1), today - timedelta(days=insights.LOOKBACK))
    cache.mkdir(exist_ok=True, parents=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(collect_month, first, last, today, cache) for first, last in months(start, today)]
        rows = [row for job in jobs for row in job.result()]
    return render_reports(dest, now, rows, coverage_start=start)
