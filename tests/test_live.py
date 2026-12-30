#!/usr/bin/env python3
"""Offline checks. No user data, platform client or live network."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/waimai-deals/scripts"
live = runpy.run_path(str(SCRIPTS / "live.py"))
guide = runpy.run_path(str(SCRIPTS / "guide.py"))
NOW = datetime(2031, 5, 22, 12, tzinfo=live["CN"])
URL = "https://www.sina.cn/news/detail/1234567890123456.html"


def post(text="花园餐厅 30-12", when="2031-05-22 11:22", num="1234567890123456"):
    return (f'<a class="post-link" href="/news/detail/{num}.html">'
            f'<div class="time">{when}<span>摘要</span></div>'
            f'<div class="post-text">{text}</div></a>')


def official(start="2031-05-01", end="2031-05-22"):
    return ('<article class="geo-card"><h3><a href="/food-delivery/news">天天津贴</a></h3>'
            f'<p>规则</p><li>活动时间：<!-- -->{start}<!-- --> 至 <!-- -->{end}</li></article>')


def fixture():
    return {"subject": "花园餐厅", "platform": "美团", "checked": "2031-05-22T11:50:00+08:00",
            "route": "搜活动，在会场里找花园餐厅。", "sources": [URL], "offers": [
                {"name": "主餐加汤", "posted": "2031-05-22T11:22:00", "goods": "33.5",
                 "shop": 2, "red": 11, "support": 5, "packing": "1.5", "delivery": "2.5",
                 "total": "19.5", "extra": {"name": "汤", "price": "1.5"}}]}


RAW = """美团回查20310522的领取记录，未新领。
权益包共3张，其中标明外卖的有2张。
示例外卖红包  满30减12元  2031-05-21至2031-05-22
示例外卖红包  满22减8元  2031-05-22至2031-05-25
"""


class DiscoveryTests(unittest.TestCase):
    def test_public_index_expiry(self):
        rows = list(live["meituan"](official() + official(end="2031-05-21")
                                    + official(start="2031-05-23") + official(end="2031-02-31"), NOW))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["use"][-1], "2031-05-22")

    def test_today_only(self):
        html = post() + post(when="2031-05-22 12:01") + post(when="2031-05-21 23:59")
        self.assertEqual([p["url"] for p in live["posts"](html, NOW)], [URL])

    def test_unlisted_brand_and_dedup(self):
        rows = list(live["posts"](post() + post(num="1234567890999999"), NOW))
        result = live["select"]("花园餐厅", rows, NOW)
        self.assertEqual(len(result["direct"]), 1)
        self.assertIn("5月22日", result["search_next"][0])
        self.assertEqual(live["select"]("花园小馆", rows, NOW)["direct"], [])

    def test_aliases_and_general_separation(self):
        rows = list(live["posts"](post("KFC 汉堡"), NOW)) + list(live["meituan"](official(), NOW))
        self.assertEqual(len(live["select"]("肯德基", rows, NOW)["direct"]), 1)
        other = live["select"]("别的牌子", rows, NOW)
        self.assertEqual((len(other["direct"]), len(other["general"])), (0, 1))

    def test_exact_channel_and_face(self):
        rows = list(live["posts"](post("甲站 38-18、美团 60-30"), NOW))
        for q in ("甲站满38减18", "满38元减18元", "60-30"):
            self.assertEqual(len(live["select"](q, rows, NOW)["direct"]), 1)
        for q in ("甲站38-14", "乙站38-18", "8-18", "38-1", "40-20"):
            self.assertFalse(live["select"](q, rows, NOW)["direct"])

    def test_distinct_channels_in_one_post(self):
        rows = list(live["posts"](post("❶甲站外卖 38-18 - ❷乙站 32-16"), NOW))
        select = live["select"]
        self.assertEqual(len(select("甲站38-18", rows, NOW)["direct"]), 1)
        self.assertFalse(select("甲站32-16", rows, NOW)["direct"])
        self.assertFalse(select("乙站38-18", rows, NOW)["direct"])
        self.assertEqual(len(select("乙站32-16", rows, NOW)["direct"]), 1)

    def test_separate_other_faces(self):
        rows = list(live["posts"](post("美团抢38-18整点领") + post("美团抢38-18整点领"), NOW))
        out = live["select"]("40-20", rows, NOW)
        self.assertEqual(out["direct"], [])
        self.assertEqual(len(out["general"]), 1)
        self.assertIn("未匹配", out["general"][0]["kind"])

    def test_details_dedup(self):
        calls = []
        def fetch(url):
            calls.append(url)
            return ""
        row = next(live["posts"](post(), NOW))
        with patch.dict(live["add_pictures"].__globals__, fetch=fetch):
            live["add_pictures"]([{"direct": [row]}, {"direct": [row]}], 3)
        self.assertEqual(calls, [URL])

    def test_sensitive_query(self):
        for q in ["收货地址", "手机13800000000", "https://example.org", "40-20 60-30", ""]:
            with self.assertRaises(ValueError):
                live["target"](q)

    def test_no_network_parameters_or_redirects(self):
        urls = []
        def read(url):
            urls.append(url)
            if url == live["SOURCES"]["美团活动"]:
                raise TimeoutError()
            return post()
        with patch.dict(live["discover"].__globals__, fetch=read):
            results = live["discover"](["花园餐厅", "30-12"], NOW)
        self.assertEqual(set(urls), set(live["SOURCES"].values()))
        self.assertEqual(len(urls), len(set(urls)))
        self.assertEqual(results["sources"][0]["status"], "TimeoutError")
        self.assertEqual(len(results["results"][0]["direct"]), 1)
        with self.assertRaises(ValueError):
            live["fetch"]("https://www.sina.cn.example.org/news/detail/1234567890123456.html")

    def test_no_short_links_in_snippets(self):
        row = next(live["posts"](post("看看 mp://xyz https://example.test/c?a=123 #小程序://商家/xxx"), NOW))
        self.assertNotIn("://", row["excerpt"])

    def test_picture_provenance(self):
        stamp = "2031-05-22 11:22"
        doc = (f'<meta property="published_time" content="{stamp}"/>'
               '<img src="http://wx2.sinaimg.cn/middle/abc.jpg">'
               '<img src="http://other.site/abc.jpg">发布于'
               '<img src="http://wx1.sinaimg.cn/middle/def.jpg">')
        self.assertEqual(live["pictures"](doc, stamp), ["https://wx2.sinaimg.cn/middle/abc.jpg"])
        self.assertEqual(live["pictures"](doc, "2031-05-20 11:22"), [])

class GuideTests(unittest.TestCase):
    def setUp(self):
        self.b = fixture()
        self.row = self.b["offers"][0]

    def test_masked_query_formats_and_last_valid_day(self):
        windows = RAW.replace("美团回查20310522的", "已回查 20310522 的").replace(
            "共3张", "共 3 张").replace("有2张", "有 2 张").replace("  ", "　")
        for report in (RAW, windows):
            when, cards = guide["receipt"](report, NOW.date())
            self.assertEqual(when, NOW.date())
            self.assertEqual(len(cards), 2)
            self.assertEqual(len(guide["receipt"](report, NOW.date() + timedelta(days=1))[1]), 1)

    def test_private_fail_closed(self):
        for wrong in (RAW + RAW, RAW.replace("2张", "3张"), RAW.replace("20310522", "20310523"),
                      "美团已返回本次领取回执。", "", RAW.replace("满30", "待核")):
            with self.assertRaises(ValueError):
                guide["receipt"](wrong, NOW.date())

    def test_missing_or_inconsistent_costs(self):
        self.row["total"] = "19.51"
        with self.assertRaises(ValueError):
            guide["shared"](self.b, NOW)
        self.row["packing"] = None
        with self.assertRaises(ValueError):
            guide["shared"](self.b, NOW)
        self.row["total"] = None
        self.assertIn("费用缺失", guide["shared"](self.b, NOW))
        self.assertNotIn("含费约", guide["private_quote"](self.b, RAW, NOW))

    def test_scopes(self):
        public = guide["shared"](self.b, NOW)
        personal = guide["private_quote"](self.b, RAW + "无关的私人信息\n", NOW)
        self.assertIn("19.5元", public)
        for text in ("私人信息", "满30减12", "满22减8", "回查"):
            self.assertNotIn(text, public)
        self.assertNotIn("私人信息", personal)
        self.assertIn("满30减12时23.5元", personal)
        self.assertIn("变为18.5元", personal)
        self.assertIn("省1元", personal)
        self.assertIn("不加津贴是22元", personal)
        self.assertIn("再减5元则为17元", personal)
        self.assertEqual(public, guide["shared"](self.b, NOW))

    def test_no_gain_at_next_threshold(self):
        raw = RAW.replace("共3张，其中标明外卖的有2张", "共3张，其中标明外卖的有3张")
        raw += "示例外卖红包  满40减14元  2031-05-21至2031-05-23\n"
        result = guide["private_quote"](self.b, raw, NOW)
        self.assertIn("多花4.5元", result)
        result = guide["private_quote"](self.b, raw.replace("满40减14", "满34减14"), NOW)
        self.assertIn("加购成本低于2元", result)

    def test_merchant_first_changes_threshold(self):
        self.row.update(shop=5, total="16.50")
        result = guide["private_quote"](self.b, RAW, NOW)
        self.assertIn("扣店券后28.5元计门槛", result)
        self.assertIn("满22减8，津贴前是24.5元", result)

    def test_no_unsupported_issuance(self):
        with self.assertRaises(ValueError):
            guide["private_quote"](self.b, RAW + "外卖券面与回查有差异。", NOW)
        no_coupon = RAW.replace("2031-05-21至2031-05-22", "2031-05-20至2031-05-21")
        no_coupon = no_coupon.replace("2031-05-22至2031-05-25", "2031-05-20至2031-05-21")
        self.assertIn("未计算个人价", guide["private_quote"](self.b, no_coupon, NOW))

    def test_restriction_to_eligible_items(self):
        self.row["eligible"] = "29.99"
        result = guide["private_quote"](self.b, RAW, NOW)
        self.assertNotIn("满30减12时", result)
        self.assertIn("满22减8时27.5元", result)

    def test_keep_extra_if_removal_loses_threshold(self):
        self.row["eligible"] = "31.49"
        self.assertNotIn("若去掉", guide["private_quote"](self.b, RAW, NOW))

    def test_no_unrelated_coupons(self):
        self.b["platform"] = "京东外卖"
        with self.assertRaises(ValueError):
            guide["private_quote"](self.b, RAW, NOW)
        self.b["platform"] = "美团"
        self.b["subject"] = "甲站38减18"
        self.b["offers"] = []
        self.assertIn("暂不报价格", guide["shared"](self.b, NOW))
        with self.assertRaises(ValueError):
            guide["private_quote"](self.b, RAW, NOW)

    def test_untrusted_public_data(self):
        for values in ({"receipt": RAW}, {"wallet": []}, {"route": "收货地址"},
                       {"route": "13800000000"}, {"route": "校区"}, {"route": "带上Token"},
                       {"sources": ["https://www.sina.cn/p?token=1"]},
                       {"sources": ["https://u:p@example.org/x"]}, {"sources": ["file:///tmp/test"]}):
            with self.assertRaises(ValueError):
                guide["shared"]({**self.b, **values}, NOW)
        self.row["name"] = "地址"
        with self.assertRaises(ValueError):
            guide["shared"](self.b, NOW)

    def test_date_guard(self):
        for values in ({"checked":"2031-05-21T23:59"}, {"checked":"2031-05-22T13:01"},
                       {"until":"2031-05-22T11:30"}):
            with self.assertRaises(ValueError):
                guide["shared"]({**self.b, **values}, NOW)
        self.row["posted"] = "2031-05-21T18:00"
        with self.assertRaises(ValueError):
            guide["shared"](self.b, NOW)

    def test_beijing_midnight(self):
        self.b["checked"] = "2031-05-21T16:03:00Z"
        self.row["posted"] = "2031-05-21T16:01:00Z"
        self.assertIn("5月22日", guide["shared"](self.b, NOW))

    def test_group_cli_ignores_stdin(self):
        now = datetime.now(live["CN"]).isoformat(timespec="seconds")
        self.b["checked"] = self.row["posted"] = now
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.json"
            p.write_text(json.dumps(self.b), encoding="utf-8")
            cli = [sys.executable, "-ISB", "-X", "utf8", str(SCRIPTS / "guide.py"), str(p)]
            result = subprocess.run(cli, input=RAW, capture_output=True, encoding="utf-8", check=True)
            self.assertIn("19.5元", result.stdout)
            self.assertNotIn("回查", result.stdout)
            self.assertNotIn("满30减12", result.stdout)


if __name__ == "__main__":
    unittest.main()
