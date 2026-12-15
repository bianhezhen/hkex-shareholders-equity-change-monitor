"""Evidence-first screens for director and institutional disclosures, never a return score."""

import re
from collections import defaultdict
from decimal import Decimal

# Explicit sample of reporting entities, not an AUM ranking. Entities in the
# same family do not count as separate confirmations, or have their shares added.
MANAGERS = {
    "BlackRock, Inc.": "贝莱德",
    "FIL Limited": "富达国际",
    "FIDELITY FUNDS": "富达国际",
    "FMR LLC": "FMR",
    "Schroders PLC": "施罗德",
    "Schroders Limited": "施罗德",
    "Norges Bank": "挪威央行",
    "GIC Private Limited": "GIC",
    "Temasek Holdings (Private) Limited": "淡马锡",
    "The Capital Group Companies, Inc.": "资本集团",
    "HHLR Advisors, Ltd.": "HHLR Advisors",
    "Wellington Management Group LLP": "惠灵顿",
    "Baillie Gifford & Co": "Baillie Gifford",
    "Lazard Asset Management LLC": "Lazard",
    "Pzena Investment Management, LLC": "Pzena",
    "Point72 Asset Management, L.P.": "Point72",
    "M&G Plc": "M&G",
    "T. Rowe Price Associates, Inc. and its Affiliates": "普信",
    "Invesco Capital Management LLC": "景顺",
    "Ping An Asset Management Co., Ltd.": "平安资管",
    "China Southern Asset Management Co., Ltd. (南方基金管理股份有限公司)": "南方基金",
    "易方达基金管理有限公司": "易方达",
    "富国基金管理有限公司": "富国基金",
    "汇添富基金管理股份有限公司": "汇添富",
    "广发基金管理有限公司": "广发基金",
    "财通基金管理有限公司": "财通基金",
    "Trivalue Capital Limited": "Trivalue",
    "Trivalue Capital Holdings Limited": "Trivalue",
}
# Bank group disclosures can include trading, lending and client positions.
# Display them separately and never use them to corroborate a manager's trade.
BANKS = {
    "JPMorgan Chase & Co.": "摩根大通", "UBS Group AG": "瑞银",
    "Morgan Stanley": "摩根士丹利", "The Goldman Sachs Group, Inc.": "高盛",
    "Barclays PLC": "巴克莱", "Citigroup Inc.": "花旗",
    "The Bank of New York Mellon Corporation": "纽约梅隆银行",
}


def estimated_hkd(event):
    """A single simple long-position form only. No FX, no summing across holders."""
    qty = re.fullmatch(r"([0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)\(L\)", event[1])
    price = re.fullmatch(r"HKD\s+([0-9]+(?:[.][0-9]+)?)", event[2])
    if not qty or not price:
        return None
    return int(Decimal(qty[1].replace(",", "")) * Decimal(price[1]))


def eligible(name):
    return not re.search(r"-\s*(?:[AＡ]股|[內内]資股|内资股)$|信託|REIT\b", name, re.I)


def participants(people):
    for index, actor in enumerate(people):
        if not eligible(actor["name"]):
            continue
        person = actor["person"]
        if actor["kind"] == "3A":
            yield index, "director", person
        elif actor["kind"] == "2":
            if person in MANAGERS:
                yield index, "manager", MANAGERS[person]
            elif person in BANKS:
                yield index, "bank", BANKS[person]


def measure(actors, people, first, period):
    """Group repeated reports without pretending to identify beneficial owners."""
    dates = defaultdict(set)
    signatures = defaultdict(set)
    largest = 0
    threshold = False
    detail = []
    for index, family in actors:
        actor = people[index]
        events = [e for e in actor["events"] if e[0] >= first]
        if not events:
            continue
        for event in events:
            day, shares, price = event[:3]
            post = re.match(r"([0-9]+(?:[.][0-9]+)?)\(L\)", event[3])
            if event[6] == "1001(L)" or (event[6] == "1201(L)" and post and Decimal(post[1]) < 5):
                threshold = True
            dates[family].add(day)
            signatures[day, shares, price].add(family)
        peak = max((estimated_hkd(e) or 0 for e in events), default=0)
        largest = max(largest, peak)
        detail.append({"id": index, "family": family, "peak": peak})
    detail.sort(key=lambda x: (-people[x["id"]][period], -x["peak"], x["id"]))
    distinct = {next(iter(names)) for names in signatures.values() if len(names) == 1}
    return {
        "actors": detail, "count": len(dates), "distinct": len(distinct),
        "days": max(map(len, dates.values()), default=0),
        "shared": sum(len(names) > 1 for names in signatures.values()),
        "peak": largest, "threshold": threshold,
    }


def signals(this, other, period, side):
    d, m = this["director"], this["manager"]
    flags = []
    if d["count"] and m["count"]:
        flags.append("高管与机构同向")
    if d["distinct"] >= 2:
        flags.append("多名高管")
    if m["distinct"] >= 2:
        flags.append("多家机构")
    if d["days"] >= (3 if period == "recent" else 8):
        flags.append("高管多日")
    if m["days"] >= (2 if period == "recent" else 4):
        flags.append("机构多日")
    if d["peak"] >= 10_000_000:
        flags.append("高管大额")
    if m["peak"] >= 100_000_000:
        flags.append("机构大额")
    if m["threshold"]:
        flags.append("机构买入申报 1001" if side == "buy" else "机构售后低于 5%")
    if (d["count"] and other["manager"]["count"]) or (m["count"] and other["director"]["count"]):
        flags.append("高管与机构分歧")
    if d["count"] and other["director"]["count"]:
        flags.append("高管双向")
    if m["count"] and other["manager"]["count"]:
        flags.append("机构双向")
    return flags


def long_percent(raw):
    match = re.match(r"^(\d+(?:\.\d+)?)\(L\)", raw)
    if match and raw.count("(L)") == 1 and Decimal(match[1]) <= 100:
        return Decimal(match[1])
    return None


def stake_trails(people, first, rows):
    """Follow actual 1001 purchases, without requiring a known fund name.

    Read each holder's own chronology before folding matching disclosures.
    Keep earlier evidence for context, never count it as activity in this period.
    """
    histories = defaultdict(list)
    for i, actor in enumerate(people):
        name, person, kind = actor["name"], actor["person"], actor["kind"]
        if kind not in ("1", "2") or not eligible(name) or person in BANKS:
            continue
        if kind == "2" and person == re.split(r"\s+-\s+", name)[0]:
            continue  # an issuer reporting its own shares
        for j, event in enumerate(actor["events"]):
            histories[name, person, kind].append((event, i, j))
    # A notice of ceasing to have a notifiable interest is not evidence of a sale.
    exits = defaultdict(set)
    for r in rows:
        if "1704(L)" in r[3]:
            exits[r[1], r[2]].add(r[0])

    groups = defaultdict(dict)
    for (name, person, kind), history in histories.items():
        history.sort(key=lambda item: (item[0][0], item[0][4]))
        if history[-1][0][0] < first:
            continue
        paths = []
        path = []
        stop_days = exits.get((name, person), set())
        for event, i, j in history:
            day, code = event[0], event[6]
            pct = long_percent(event[3])
            if path and any(path[-1][0][0] <= stop <= day for stop in stop_days):
                path = []
            if code == "1001(L)":
                path = []
                if pct is not None and pct >= 5:
                    paths.append(path)
                    path.append((event, i, j))
            elif path:
                path.append((event, i, j))
                if code == "1201(L)" and pct is not None and pct < 5:
                    path = []
        for path in paths:
            opening = path[0][0]
            base = long_percent(opening[3])
            flags = {"buy": [], "sell": []}
            if opening[0] >= first:
                flags["buy"].append("买入举牌")
            highest = base
            sale = False
            for event, i, j in path[1:]:
                if event[0] <= opening[0]:
                    continue
                if event[6] == "1201(L)":
                    sale = True
                    if event[0] >= first:
                        flags["sell"].append("举牌后减持")
                elif not sale and event[6] == "1101(L)":
                    pct = long_percent(event[3])
                    if pct is not None and pct > base:
                        highest = max(highest, pct)
                        if event[0] >= first:
                            flags["buy"].append("举牌后加仓")
            if flags["buy"] and highest >= 7:
                flags["buy"].append("举牌达 7%")
            # Missing prices are common in duplicate fund/manager reports. Require
            # matching dates, codes, quantities AND post-event holdings and ratios.
            signature = tuple((e[0], e[6], e[1], e[7], e[3]) for e, _, _ in path)
            if any(not e[1] or not e[7] or not e[3] for e, _, _ in path):
                signature += (person,)
            end = next((d for d in sorted(stop_days) if d >= path[-1][0][0]), None)
            for side, labels in flags.items():
                if not labels:
                    continue
                group = groups[name, side]
                key = (signature, end)
                if key not in group:
                    group[key] = {"flags": list(dict.fromkeys(labels)), "paths": [], "exit": end}
                group[key]["paths"].append([[i, j] for _, i, j in path])
    for (name, side), grouped in groups.items():
        for item in grouped.values():
            item["paths"].sort(key=lambda path: (people[path[0][0]]["kind"] != "1",
                                                 not people[path[0][0]]["events"][path[0][1]][2]))
        yield name, side, sorted(grouped.values(), key=lambda v: (
            "举牌后加仓" not in v["flags"], "举牌达 7%" not in v["flags"], -len(v["paths"][0])))


def screen_actions(people, first, period, rows=()):
    by_name = defaultdict(lambda: defaultdict(list))
    for index, role, family in participants(people):
        actor = people[index]
        if actor[period]:
            by_name[actor["name"]][actor["side"], role].append((index, family))
    for name, side, trails in stake_trails(people, first, rows):
        by_name[name][side, "holder"] = trails
    result = []
    for name, grouped in sorted(by_name.items()):
        item = {"name": name}
        for side in ("buy", "sell"):
            item[side] = {role: measure(grouped[side, role], people, first, period)
                          for role in ("director", "manager", "bank")}
        for side, opposite in (("buy", "sell"), ("sell", "buy")):
            part = item[side]
            trails = grouped[side, "holder"]
            part["holder"] = {"count": len(trails), "trails": trails}
            labels = signals(part, item[opposite], period, side)
            labels.extend(flag for t in trails for flag in t["flags"])
            part["flags"] = list(dict.fromkeys(labels))
        if item["buy"]["flags"] or item["sell"]["flags"]:
            result.append(item)
    return result
