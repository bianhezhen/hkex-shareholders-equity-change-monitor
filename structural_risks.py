"""Keep loan/derivative, placing and security-interest evidence apart from sales."""

import re
from collections import defaultdict

from capital_actions import BANKS

PLACINGS = {
    "1209": "配出旧股", "1210": "配售中新股发行",
    "1010": "承配获股", "1110": "承配获股", "1011": "配出后获新股", "1111": "配出后获新股",
}
TOKEN = re.compile(r"(\d{4,5})\(([LSP])\)")
SHORT = {f"1401{i}" for i in range(1, 6)}
EXPIRY = {f"1501{i}" for i in range(1, 6)}


def tags(reason):
    tokens = TOKEN.findall(reason)
    if "".join(f"{k}({side})" for k, side in tokens) != reason:
        return {}
    longs = {k for k, side in tokens if side == "L"}
    shorts = {k for k, side in tokens if side == "S"}
    result = {}
    if "1313" in longs and SHORT & shorts:
        result["combo"] = "借出并负有交股义务" if "14012" in shorts else "借出并增加衍生工具淡仓"
    elif {"1312", "1314"} & longs and EXPIRY & shorts:
        result["follow"] = "归还与到期或注销"
    elif {"1203", "1304"} & longs:
        result["follow"] = "交付或被行权待核"
    if longs & PLACINGS.keys():
        result["placing"] = "、".join(PLACINGS[k] for k in sorted(longs) if k in PLACINGS)
    if "1305" in longs:
        result["pledge"] = "提供保证"
    elif "1306" in longs:
        result["release"] = "解除保证"
    return result


def position(row):
    """Only unambiguous post-event share counts. An omitted short is unknown."""
    pairs = re.findall(r"([0-9,]+)\(([LS])\)", row[6])
    if len(pairs) != 2 or {side for _, side in pairs} != {"L", "S"}:
        return None
    if not all(re.fullmatch(r"[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+", qty) for qty, _ in pairs):
        return None
    return {side: int(qty.replace(",", "")) for qty, side in pairs}


def risk_review(rows, first, form_type):
    """Group by exact security and holder. A prior endpoint can predate this window."""
    histories = defaultdict(list)
    for row in rows:
        kind = form_type(row)
        if kind not in ("3A", "1", "2"):
            continue
        histories[row[1], row[2], kind].append(row)
    sections = {key: [] for key in ("combo", "short", "follow", "placing", "pledge", "threshold")}
    for (name, person, kind), history in sorted(histories.items()):
        history.sort(key=lambda r: (r[0], r[8]))
        if history[-1][0] < first:
            continue
        bank = kind == "2" and person in BANKS
        scope = [row for row in history if row[0] >= first]

        def entry(row, label):
            return [row[0], row[3], row[4], row[6], row[7], row[9], label]

        def add(key, events):
            sections[key].append(dict(name=name, person=person, kind=kind, bank=bank, events=events))

        grouped = defaultdict(list)
        for row in scope:
            for key, label in tags(row[3]).items():
                grouped[key].append(entry(row, label))
            if kind in ("1", "2"):
                post = re.match(r"([0-9]+(?:[.][0-9]+)?)\(L\)", row[7])
                if row[3] == "1001(L)":
                    grouped["threshold"].append(entry(row, "买入申报"))
                elif row[3] == "1201(L)" and post and float(post[1]) < 5:
                    grouped["threshold"].append(entry(row, "售后低于 5%"))
        for key in ("combo", "follow", "placing", "pledge", "threshold"):
            if not grouped[key] or (bank and key == "pledge"):
                continue
            events = grouped[key]
            if key == "pledge":
                events = sorted(events + grouped["release"])
            add(key, events)
        # Walk back while both sides are explicit and the reported L stays
        # constant. Use at most one observation before the window.
        prior = [row for row in history if row[0] < first]
        end = position(scope[-1])
        if not end:
            continue
        series = []
        for row in reversed(prior[-1:] + scope):
            point = position(row)
            if not point or point["L"] != end["L"]:
                break
            series.append(row)
        series.reverse()
        if series[0][0] == series[-1][0]:
            continue
        start = position(series[0])
        if start["S"] >= end["S"]:
            continue
        # A conflicting same-day observation makes the endpoint ambiguous.
        if any(position(row) != (start if row[0] == series[0][0] else end)
               for row in history if row[0] in (series[0][0], series[-1][0])):
            continue
        add("short", [entry(series[0], "期前参照" if series[0][0] < first else "参照"), entry(series[-1], "末份")])
        sections["short"][-1]["delta"] = end["S"] - start["S"]
    for values in sections.values():
        values.sort(key=lambda v: (v["events"][-1][0], v.get("delta", 0)), reverse=True)
        values.sort(key=lambda v: (v["bank"], v["kind"] != "3A"))
    return sections
