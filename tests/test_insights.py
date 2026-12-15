import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from bs4 import BeautifulSoup

import insights
import market_reports
from capital_actions import estimated_hkd
from disclosure_notes import verified_notes
from structural_risks import tags


def filing(serial, reason="1101(L)", day="2026-12-10", holder="甲", kind="3A",
           name="示例 - H股", qty="10,000(L)", price="HKD 12.3", post="50,000(L)", pct="5.25(L)"):
    url = f"https://di.hkex.com.hk/di/NSForm{kind}.aspx?fn={serial}&lang=ZH&g_lang=zh-HK"
    return [day, name, holder, reason, qty, price, post, pct, serial, url]


def analyze(*rows):
    return insights.analyze(rows, date(2026, 12, 15), date(2026, 1, 1))


class InsightsTests(unittest.TestCase):
    def test_screens_and_matching_references(self):
        old, withdrawn = filing("DA0"), filing("DA1")
        old[8] += "(已被DA2取替)"
        withdrawn[8] += "(撤回)"
        new = filing("DA2")
        new[8] += "(取替DA0)"
        data = analyze(old, withdrawn, new, new)
        self.assertEqual(data["recent"]["raw"], 4)
        self.assertEqual(data["recent"]["valid"], 1)
        self.assertEqual(data["people"][0]["recent"], 1)
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            analyze(new, filing("DA2", holder="乙"))
        for bad in ("https://example.org/click", "javascript:alert(0)", filing("DA3")[-1]):
            with self.assertRaisesRegex(ValueError, "reference"):
                analyze(new[:-1] + [bad])

    def test_1001_and_simple_purchases_not_mixed_codes(self):
        data = analyze(filing("CS1", "1001(L)", holder="FMR LLC", kind="2"),
                       filing("DA2"), filing("DA3", "1001(L)14015(S)"), filing("DA4", "1201(S)"),
                       filing("DA5", "1101(L)14012(S)"), filing("DA6", "1313(L)"))
        self.assertEqual(data["recent"]["buy"]["forms"], 2)
        self.assertEqual(data["recent"]["buy"]["days"], 1)
        self.assertEqual(data["recent"]["sell"]["forms"], 0)
        self.assertEqual(len(data["people"]), 2)
        self.assertEqual(data["risks"]["recent"]["combo"], [])
        self.assertEqual(len(data["risks"]["recent"]["threshold"]), 1)
        flags = data["capital"]["recent"][0]["buy"]["flags"]
        self.assertIn("机构买入申报 1001", flags)
        self.assertIn("高管与机构同向", flags)

    def test_opposing_actors_and_threshold_round_trip(self):
        rows = [filing("DA1"), filing("CS1", "1201(L)", holder="BlackRock, Inc.", kind="2",
                                     pct="4.98(L)0.14(S)")]
        a = analyze(*rows)["capital"]["recent"][0]
        for side in ("buy", "sell"):
            self.assertIn("高管与机构分歧", a[side]["flags"])
        self.assertIn("机构售后低于 5%", a["sell"]["flags"])
        rows.append(filing("CS2", "1001(L)", "2026-11-30", "BlackRock, Inc.", "2"))
        b = analyze(*rows)["capital"]["recent"][0]
        for side in ("buy", "sell"):
            self.assertIn("机构双向", b[side]["flags"])

    def test_unlisted_holder_and_manager_share_one_path_but_not_multiple_signals(self):
        rows = []
        for i, (day, pct, post) in enumerate([("06-25", "5.27", "2,228,000"),
                                              ("06-29", "6.16", "2,604,800"),
                                              ("07-07", "7.82", "3,305,000")]):
            for j, (kind, person) in enumerate([("1", "未列名个人"), ("2", "未列名法团"), ("2", "基金甲")]):
                rows.append(filing(f"REF{i}{j}", "1001(L)" if not i else "1101(L)",
                                   "2026-" + day, person, kind, pct=pct + "(L)",
                                   post=post + "(L)", price="" if j == 2 else "HKD 15.00"))
        result = analyze(*reversed(rows))
        self.assertFalse(result["capital"]["recent"])
        item = result["capital"]["year"][0]["buy"]
        self.assertEqual(item["flags"], ["买入举牌", "举牌后加仓", "举牌达 7%"])
        self.assertEqual(item["holder"]["count"], 1)
        paths = item["holder"]["trails"][0]["paths"]
        self.assertEqual(len(paths), 3)
        events = [result["people"][i]["events"][j] for i, j in paths[0]]
        self.assertEqual([e[3] for e in events], ["5.27(L)", "6.16(L)", "7.82(L)"])
        self.assertEqual(events[-1][7], "3,305,000(L)")

    def test_entry_followup_and_sale_have_independent_windows(self):
        entry = filing("IS1", "1001(L)", "2026-11-01", kind="1")
        add = filing("IS2", day="2026-12-02", kind="1", pct="7.10(L)")
        sale = filing("IS3", "1201(L)", "2026-12-06", kind="1", pct="4.85(L)")
        result = analyze(entry, add, sale)
        recent = result["capital"]["recent"][0]
        self.assertEqual(recent["buy"]["flags"], ["举牌后加仓", "举牌达 7%"])
        self.assertEqual(recent["sell"]["flags"], ["举牌后减持"])
        self.assertIn("买入举牌", result["capital"]["year"][0]["buy"]["flags"])
        later = filing("IS4", day="2026-12-12", kind="1", pct="8.10(L)")
        sold = analyze(entry, sale, later)["capital"]["recent"][0]
        self.assertFalse(sold["buy"]["flags"])
        self.assertEqual(sold["sell"]["flags"], ["举牌后减持"])
        stopped = analyze(entry, filing("IS5", "1704(L)", "2026-12-03", kind="1"), later)
        self.assertFalse(stopped["capital"]["recent"])
        self.assertEqual(stopped["capital"]["year"][0]["buy"]["holder"]["trails"][0]["exit"], "2026-12-03")

    def test_holder_screen_uses_long_pct_and_separate_subjects(self):
        self.assertFalse(analyze(
            filing("P1", "1001(L)", kind="1", pct="4.99(L)7.82(S)"),
            filing("P2", "1001(L)14012(S)", kind="1", pct="7.82(L)"),
            filing("P3", "1001(L)", holder="UBS Group AG", kind="2", pct="7.82(L)"),
            filing("P4", "1001(L)", holder="示例", kind="2", pct="7.82(L)"),
            filing("P5", "1001(L)", name="示例 - 內資股", kind="1", pct="7.82(L)"),
        )["capital"]["year"])
        entry = filing("P6", "1001(L)", kind="1", pct="5.00(L)")
        add = filing("P7", day="2026-12-12", kind="1", pct="7.82(L)", holder="另一人")
        same_day = filing("P8", kind="1", pct="7.82(L)")
        self.assertEqual(analyze(entry, add, same_day)["capital"]["year"][0]["buy"]["flags"],
                         ["买入举牌"])
        high = filing("P9", "1001(L)", kind="2", pct="7.00(L)0.25(S)")
        self.assertEqual(analyze(high)["capital"]["year"][0]["buy"]["flags"],
                         ["买入举牌", "举牌达 7%"])

    def test_overlap_manager_family_and_banks(self):
        data = analyze(filing("DA1"), filing("DA2", holder="乙"),
                       filing("CS1", holder="FIL Limited", kind="2"),
                       filing("CS2", holder="FIDELITY FUNDS", kind="2"),
                       filing("CS3", holder="Morgan Stanley", kind="2"),
                       filing("CS4", holder="Morgan Stanley", kind="2", name="银行单独披露", qty="50,000,000(L)"))
        self.assertEqual(len(data["capital"]["recent"]), 1)
        buy = data["capital"]["recent"][0]["buy"]
        self.assertEqual(buy["director"]["shared"], 1)
        self.assertEqual(buy["manager"]["count"], 1)
        self.assertEqual(buy["bank"]["count"], 1)
        self.assertNotIn("多名高管", buy["flags"])
        self.assertNotIn("多家机构", buy["flags"])

    def test_date_boundaries_and_evidence(self):
        dates = ["10-14", "10-15", "11-14", "11-15", "11-16", "11-16", "12-15", "12-16"]
        data = analyze(*(filing(f"DA{i}", day="2026-" + d) for i, d in enumerate(dates)))
        actor = data["people"][0]
        self.assertEqual((actor["recent"], actor["previous"], actor["year"]), (3, 2, 6))
        self.assertEqual(data["lagged"]["end"], "2026-12-08")
        self.assertEqual(data["lagPrevious"]["start"], "2026-10-08")
        self.assertEqual(data["capital"]["recent"][0]["buy"]["flags"], ["高管多日"])
        self.assertFalse(data["capital"]["year"])
        self.assertFalse(analyze()["people"])

    def test_pledge_and_placing_are_not_sales(self):
        data = analyze(filing("DA1", "1305(L)", name="测试 - A股"), filing("DA2", "1306(L)", name="测试 - A股"),
                       filing("DA3", "1209(L)"), filing("DA4", "1210(L)1502(S)"),
                       filing("DA5", "1111(L)"), filing("DA6", "1109(L)"))
        self.assertFalse(data["people"])
        risk = data["risks"]["recent"]
        self.assertEqual(len(risk["pledge"][0]["events"]), 2)
        self.assertEqual(len(risk["placing"][0]["events"]), 3)
        self.assertNotEqual(tags("1209(L)"), tags("1210(L)"))
        self.assertFalse(tags("1109(L)"))

    def test_same_form_and_comparable_stock_positions(self):
        rows = [filing("IS0", "1313(L)14015(S)", "2026-11-01", kind="1", post="100(L)10(S)"),
                filing("IS1", "14012(S)1313(L)", kind="1", post="100(L)60(S)")]
        risk = analyze(*rows)["risks"]["recent"]
        self.assertEqual(risk["short"][0]["delta"], 50)
        self.assertEqual(risk["short"][0]["events"][0][-1], "期前参照")
        self.assertEqual(len(risk["combo"]), 1)
        self.assertIn("交股义务", risk["combo"][0]["events"][0][-1])
        self.assertFalse(tags("1313(L)14012(L)"))
        self.assertFalse(tags("1313(L)1402(S)"))
        self.assertFalse(tags("1313(L)14015(S)malformed"))
        for post in ("100(L)", "101(L)70(S)", "100(L)4(S)"):
            rows[1][6] = post
            self.assertFalse(analyze(*rows)["risks"]["recent"]["short"])
        data = analyze(*rows, filing("IS2", "1312(L)15012(S)", "2026-12-11", kind="1"))
        self.assertEqual(len(data["risks"]["year"]["follow"]), 1)
        self.assertFalse(data["people"])

    def test_form_specific_comments_expire(self):
        people = analyze(filing("CS20261203E00260", "1001(L)", kind="2"))["people"]
        self.assertTrue(verified_notes(people, "2026-12-01"))
        self.assertFalse(verified_notes(people, "2026-12-11"))
        self.assertFalse(verified_notes([], "2026-12-01"))

    def test_amount_and_share_classes(self):
        self.assertEqual(estimated_hkd(["", "1,000(L)", "HKD 10.33"]), 10330)
        for qty, price in [("10(S)", "HKD 10"), (",,(L)", "HKD 10"), ("50(L)", "USD 30"),
                           ("50(L)", ""), ("1(L)1(S)", "HKD 100")]:
            self.assertIsNone(estimated_hkd(["", qty, price]))
        data = analyze(filing("DA1", qty="2,000,000(L)", name="测试 - A股"),
                       filing("DA2", qty="2,000,000(L)", name="测试 - H股"))
        self.assertEqual(len(data["capital"]["year"]), 1)
        self.assertEqual(data["year"]["buy"]["names"], 2)

    def test_offline_regeneration_escapes_input_and_checks_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            bad = "</script><b>example</b>"
            nav = market_reports.render_reports(dest, datetime(2026, 12, 15), [filing("DA1", holder=bad)])
            (dest / "index.html").write_text(nav)
            for _ in range(2):
                insights.from_site(dest)
            self.assertEqual((dest / "index.html").read_text().count('href="insights.html"'), 1)
            text = (dest / "insights.html").read_text()
            self.assertNotIn(bad, text)
            parsed = json.loads(BeautifulSoup(text, "html.parser").select_one("#analysis").string)
            self.assertEqual(parsed["people"][0]["person"], bad)
            latest = dest / "latest.html"
            latest.write_text(latest.read_text().replace("DA1", "DA2"))
            with self.assertRaisesRegex(ValueError, "same snapshot"):
                insights.from_site(dest)
