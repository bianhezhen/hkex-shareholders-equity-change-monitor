"""Summarize the same HKEX event-date rows as the two market views."""

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

from capital_actions import BANKS, MANAGERS, screen_actions
from disclosure_notes import verified_notes
from structural_risks import risk_review

TEMPLATES = Path(__file__).resolve().parent / "templates"
LINK = ('<a href="insights.html"><span><strong>股东权益变动洞察</strong>'
        '<small>机会清单、风险清单与股份担保</small></span>'
        '<span class="dates">近期对比 · 今年以来</span></a>')
DIRECTIONS = {"1001(L)": "buy", "1101(L)": "buy", "1201(L)": "sell"}
WINDOW = 31  # Same inclusive dates as latest.html: today minus 30 days through today.
LOOKBACK = 2 * WINDOW + 7 - 1
FORM_TYPES = ("3A", "2", "1", "其他")


def form_type(row):
    return {"NSForm3A.aspx": "3A", "NSForm2.aspx": "2", "NSForm1.aspx": "1"}.get(
        row[9].split("?")[0].rsplit("/", 1)[-1], "其他")


def screen(rows):
    """Reject inconsistent duplicate IDs. HKEX flags superseded originals on the list."""
    unique = {}
    for row in rows:
        link = urlsplit(row[9])
        serial = parse_qs(link.query).get("fn", [""])[0]
        primary = re.match(r"[A-Za-z0-9]+", row[8])
        if (link.scheme != "https" or link.netloc != "di.hkex.com.hk"
                or not re.fullmatch(r"/di/NSForm[A-Za-z0-9]+[.]aspx", link.path)
                or not primary or primary[0] != serial):
            raise ValueError("Invalid disclosure reference")
        if serial in unique and unique[serial] != row:
            raise ValueError("Inconsistent forms for the same serial number")
        unique[serial] = row
    return [r for r in unique.values() if "已被" not in r[8] and "撤回" not in r[8]]


def summarize(rows):
    counts = Counter(row[3] for row in rows)
    summary = {
        "valid": len(rows),
        "securities": len({r[1] for r in rows}),
        "loans": counts["1313(L)"] + counts["1314(L)"],
        "otherEvents": counts["1113(L)"] + counts["1213(L)"],
    }
    for side in ("buy", "sell"):
        matching = [row for row in rows if DIRECTIONS.get(row[3]) == side]
        # Do not add up the quantities of filers reporting the same underlying shares.
        days = Counter(name for name, day in {(r[1], r[0]) for r in matching})
        kinds = Counter(map(form_type, matching))
        summary[side] = {
            "forms": len(matching), "names": len(days), "days": sum(days.values()),
            "single": sum(n == 1 for n in days.values()),
            "repeat": sum(n >= 3 for n in days.values()),
            "roles": {key: kinds[key] for key in FORM_TYPES},
        }
    return summary


def participants(rows, year, recent, previous, comparable):
    """One row per security, discloser, form type and direction, with original evidence."""
    groups = defaultdict(list)
    for row in rows:
        if row[3] in DIRECTIONS:
            groups[row[1], row[2], form_type(row), DIRECTIONS[row[3]]].append(row)
    result = []
    for (name, person, kind, side), members in sorted(groups.items()):
        dates = {v[0] for v in members}
        year_days = sum(d >= year for d in dates)
        recent_days = sum(d >= recent for d in dates)
        if not (year_days or recent_days):
            continue
        previous_days = sum(previous <= d < recent for d in dates) if comparable else None
        events = [[v[0], v[4], v[5], v[7], v[8], v[9], v[3], v[6]]
                  for v in sorted(members, key=lambda r: (r[0], r[8]), reverse=True)
                  if v[0] >= min(year, recent)]
        result.append(dict(name=name, person=person, kind=kind, side=side, year=year_days,
                           recent=recent_days, previous=previous_days, events=events))
    return result


def analyze(rows, today, available_from):
    year = today.replace(month=1, day=1)
    start = today - timedelta(days=WINDOW - 1)
    previous = start - timedelta(days=WINDOW)
    shift = timedelta(days=7)
    raw = [r for r in rows if available_from.isoformat() <= r[0] <= today.isoformat()]
    valid = screen(raw)

    def period(first, last):
        if first < available_from:
            return None
        a, b = first.isoformat(), last.isoformat()
        data = summarize([r for r in valid if a <= r[0] <= b])
        return dict(data, start=a, end=b, raw=sum(a <= r[0] <= b for r in raw))

    monthly = defaultdict(list)
    for row in valid:
        if row[0] >= year.isoformat():
            monthly[int(row[0][5:7])].append(row)
    months = [summarize(monthly[m]) for m in range(1, today.month + 1)]
    people = participants(valid, year.isoformat(), start.isoformat(), previous.isoformat(),
                          previous >= available_from)
    windows = {"recent": start.isoformat(), "year": year.isoformat()}
    return {
        "date": today.isoformat(), "latest": max((r[0] for r in valid), default=None),
        "year": period(year, today), "recent": period(start, today),
        "previous": period(previous, start - timedelta(days=1)),
        "lagged": period(start - shift, today - shift),
        "lagPrevious": period(previous - shift, start - shift - timedelta(days=1)),
        "week": period(today - timedelta(days=6), today),
        "months": months, "people": people,
        "managers": MANAGERS, "banks": BANKS,
        "capital": {key: screen_actions(people, first, key, valid) for key, first in windows.items()},
        "notes": {key: verified_notes(people, first) for key, first in windows.items()},
        "risks": {key: risk_review(valid, first, form_type) for key, first in windows.items()},
    }


def write_insights(dest, today, rows, available_from):
    result = analyze(rows, today, available_from)
    if not result["year"] or not result["recent"]:
        raise ValueError("Missing year-to-date or latest coverage")
    payload = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    page = (TEMPLATES / "insights.html.in").read_text(encoding="utf-8")
    scripts = [(TEMPLATES / name).read_text(encoding="utf-8") for name in ("insights.js", "actions.js")]
    page = page.replace("/* INSIGHT_JS */", "\n".join(scripts))
    (dest / "insights.html").write_text(page.replace("{{data}}", payload.replace("<", r"\u003c")),
                                        encoding="utf-8")


def from_site(dest):
    """Add insights offline to a previously built site, without rereading local watchlists."""
    pages = []
    for name in ("ytd.html", "latest.html"):
        soup = BeautifulSoup((dest / name).read_text(encoding="utf-8"), "html.parser")
        window = re.search(r"事件日期 (\d{4}-\d{2}-\d{2}) → (\d{4}-\d{2}-\d{2})", soup.get_text())
        if not window or not soup.select_one("#filings"):
            raise ValueError(f"Unknown snapshot format: {name}")
        pages.append((date.fromisoformat(window[1]), date.fromisoformat(window[2]),
                      json.loads(soup.select_one("#filings").string)))
    (year, today, ytd), (start, end, latest) = pages
    if (end != today or year != today.replace(month=1, day=1)
            or start != today - timedelta(days=WINDOW - 1)
            or [r for r in ytd if r[0] >= start.isoformat()] != [r for r in latest if r[0] >= year.isoformat()]):
        raise ValueError("Year-to-date and latest reports do not share the same snapshot")
    index = dest / "index.html"
    text = index.read_text(encoding="utf-8")
    nav = '<nav class="latest" aria-label="全市场权益披露">'
    if nav not in text:
        raise ValueError("Missing market navigation")
    combined = ytd + [r for r in latest if r[0] < year.isoformat()]
    write_insights(dest, today, combined, min(year, start))
    text = re.sub(r'<a href="insights[.]html">.*?</a>', '', text)
    index.write_text(text.replace(nav, nav + LINK, 1), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path, help="Existing directory containing ytd.html and latest.html")
    from_site(parser.parse_args().site)
