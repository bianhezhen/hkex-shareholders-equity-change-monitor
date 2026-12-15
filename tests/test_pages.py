import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

import build_site
import market_reports
from generate_all_html_v1 import COLUMNS, fetch_market


def page(start, end, offset=0, count=1, total=1, related=False):
    headers = "".join(f"<th>{name.replace('買入/賣出', '買入／賣出')}</th>" for name in COLUMNS)
    html = [f'<span id="lblSCStartDate">{start:%d/%m/%Y}</span>',
            f'<span id="lblSCEndDate">{end:%d/%m/%Y}</span>',
            f'<span id="lblRecCount">{total}</span>',
            f'<span id="lblRecRange">{offset + 1} - {offset + count}</span>',
            f'<table id="grdPaging"><tr>{headers}</tr>']
    for n in range(offset, offset + count):
        ref = f"CS{end:%Y%m%d}E{n:05}"
        link = f'<a href="NSForm2.aspx?fn={ref}">{ref}</a>'
        values = [link, end.strftime("%d/%m/%Y"), "示例公司", "甲", "1101(L)",
                  "100(L)", "HKD 1.2", "500(L)", "5(L)", "", ""]
        if related and n == 0:
            values[0] = values[1] = ""
        html.append("<tr>" + "".join(f"<td>{v}</td>" for v in values) + "</tr>")
    return SimpleNamespace(content=("".join(html) + "</table>").encode())


class PagesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.site = self.root / "site"
        self.day = date(2026, 1, 5)

    @patch("generate_all_html_v1._http_get")
    def test_pagination_counts_unlinked_rows_and_fullwidth_quantity_header(self, get):
        get.side_effect = [page(self.day, self.day, 0, 50, 51, True),
                           page(self.day, self.day, 50, 1, 51)]
        frame = fetch_market(self.day, self.day)
        self.assertEqual(len(frame), 50)
        self.assertEqual(frame.iloc[0, 5], "100(L)")
        self.assertTrue(frame.iloc[-1, 0].endswith("00050"))
        self.assertTrue(get.call_args.args[0].endswith("&pg=2"))

    @patch("generate_all_html_v1._http_get")
    def test_repeated_page_fails(self, get):
        get.return_value = page(self.day, self.day, 0, 50, 100)
        with self.assertRaisesRegex(ValueError, "repeated"):
            fetch_market(self.day, self.day)

    @patch("generate_all_html_v1._http_get")
    def test_incomplete_page_fails(self, get):
        get.return_value = page(self.day, self.day, 0, 49, 51)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            fetch_market(self.day, self.day)

    def test_fixed_archive_allowlist_and_no_stale_output(self):
        build_site.build(self.site)
        self.assertEqual({p.name for p in self.site.iterdir()}, {"index.html", *build_site.ARCHIVES})
        with self.assertRaises(FileExistsError):
            build_site.build(self.site)
        with patch.dict(build_site.ARCHIVES, {next(iter(build_site.ARCHIVES)): "bad"}):
            with self.assertRaisesRegex(ValueError, "changed"):
                build_site.build(self.root / "invalid")

    @patch("generate_all_html_v1._http_get")
    def test_year_boundary_and_safe_rendering(self, get):
        def requested_page(url):
            args = parse_qs(urlsplit(url).query)
            return page(*(datetime.strptime(args[k][0], "%d/%m/%Y").date() for k in ("scsd", "sced")))

        get.side_effect = requested_page
        self.site.mkdir()
        nav = market_reports.refresh(self.site, datetime(2026, 1, 5), self.root / "cache")
        self.assertIn("insights.html", nav)
        insight = BeautifulSoup((self.site / "insights.html").read_text(), "html.parser")
        data = json.loads(insight.select_one("#analysis").string)
        self.assertEqual(data["year"]["raw"], 1)
        self.assertEqual(data["recent"]["raw"], 2)
        self.assertEqual(data["previous"]["raw"], 1)
        self.assertEqual(data["lagPrevious"]["raw"], 1)
        for name, count in [("ytd.html", 1), ("latest.html", 2)]:
            self.assertIn(name, nav)
            soup = BeautifulSoup((self.site / name).read_text(), "html.parser")
            self.assertEqual(len(json.loads(soup.select_one("#filings").string)), count)
        with self.assertRaisesRegex(ValueError, "No recent"):
            market_reports.render_reports(self.site, datetime(2026, 1, 5), [])
        payload = "</script><b>example</b>"
        market_reports.render_reports(self.site, datetime(2026, 1, 5), [["2026-01-05", payload] + [""] * 8])
        self.assertNotIn(payload, (self.site / "latest.html").read_text())

    @patch("generate_all_html_v1._http_get")
    def test_closed_month_cache_expires(self, get):
        start, end = date(2026, 1, 1), date(2026, 1, 31)
        get.return_value = page(start, end)
        for day in (6, 7, 13, 14):
            market_reports.collect_month(start, end, date(2026, 3, day), self.root)
        self.assertEqual(get.call_count, 2)
