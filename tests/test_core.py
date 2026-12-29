"""Offline tests. No account or network required."""
import copy
import json
from pathlib import Path
import runpy
import unittest
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
MT = ROOT / "skills" / "meituan-local"
quote_meal = runpy.run_path(str(MT / "scripts/menu_quote.py"))["evaluate"]
links = runpy.run_path(str(ROOT / "tools/meituan_link.py"))
check_link = links["check"]
inspect_entry = links["inspect_entry"]
check_receipt = runpy.run_path(str(MT / "本机封装源码/receipt.py"))["check"]
OPTIONS = "各可用优惠中较低的组合"


class BasketTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/basket.json").read_text(encoding="utf-8"))

    def test_saving(self):
        result = quote_meal(self.data)
        self.assertEqual(result["原单含费预估"], "28.00")
        self.assertEqual(result[OPTIONS][0]["含费预估"], "23.00")
        self.assertEqual(result[OPTIONS][0]["比不加购多花"], "-5.00")

    def test_no_add_when_prices_tie(self):
        self.data["base"].update(amount=30, eligible=30)
        self.data["extras"][0].update(amount=8, eligible=8)
        self.assertEqual(quote_meal(self.data)[OPTIONS][0]["加购"], [])

    def test_packaging_can_reverse_choice(self):
        self.data["extras"][0]["packing"] = 6
        self.assertEqual(quote_meal(self.data)[OPTIONS][0]["加购"], [])

    def test_ineligible_item(self):
        self.data["extras"][0]["eligible"] = 0
        self.assertEqual(quote_meal(self.data)[OPTIONS][0]["含费预估"], "28.00")

    def test_missing_delivery(self):
        self.data["base"].pop("delivery")
        self.assertFalse(quote_meal(self.data)[OPTIONS])

    def test_allowance_only_if_confirmed(self):
        self.data["allowance"] = dict(name="津贴", min=20, off=3, basis="goods")
        baseline = quote_meal(copy.deepcopy(self.data))[OPTIONS][0]
        self.assertEqual(baseline["含费预估"], "23.00")
        self.data["coupons"][1]["stack"] = True
        self.assertEqual(quote_meal(self.data)[OPTIONS][0]["含费预估"], "20.00")

    def test_receipt_is_not_empty(self):
        self.assertEqual(check_receipt({"success":True, "code":0, "coupons":[]}, {})["发券回执"], "未确认")


class LinkTests(unittest.TestCase):
    def test_desktop_actions(self):
        code = "#小程序://美团外卖/每日活动/EXAMPLEONLY"
        self.assertEqual(inspect_entry(code)["shortCode"], code)
        self.assertNotIn("url", inspect_entry(code))
        url = "https://example.meituan.com/sale?a=1"
        card = "<pagepath>pages/web?url=" + quote(url, safe="") + "</pagepath>"
        self.assertEqual(inspect_entry(card)["url"], url)

    def test_no_action_for_ambiguous_or_private_data(self):
        for value in ["pages/coupons/index", "#小程序://美团/ONE #小程序://美团/TWO",
                      "https://example.meituan.com/?uid=1234",
                      "https://meituan.com/?url=https%3A%2F%2Fexample.net",
                      "https://meituan.com/?%74oken=fake", "https://meituan.com@invalid.com",
                      "https://evilmeituan.com", "https://meituan.com:444/",
                      "https://meituan.com/?x=13900000001", "券" * 100000]:
            self.assertEqual(set(inspect_entry(value)), {"message"})

    def test_short_code_is_not_an_activity_url(self):
        self.assertNotIn("网址", check_link("#小程序://美团/EXAMPLEONLY", True))

    def test_embedded_link(self):
        url = "https://example.meituan.com/path?a=1&b=2"
        path = "pages/web-view/web-view?type=DIRECT&webviewUrl=" + quote(url, safe="")
        for body in [path, "<pagepath><![CDATA["+path+"]]></pagepath>", json.dumps({"data":{"path":path}})]:
            self.assertNotIn("网址", check_link(body))
            self.assertEqual(check_link(body, True)["网址"], url)

    def test_rejected_urls(self):
        for s in ["https://meituan.com.invalid/", "https://user@meituan.com/",
                  "http://meituan.com/", "https://meituan.com/?token=sample", "pages/a?id=1"]:
            self.assertNotIn("网址", check_link(s, True))


if __name__ == "__main__":
    unittest.main()
