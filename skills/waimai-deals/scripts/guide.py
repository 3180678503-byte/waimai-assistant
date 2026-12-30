#!/usr/bin/env python3
"""将Agent查证的公开资料整理成群版。个人试算另用 --personal 从本机管道读官方query回执。
输入规范见同目录上一级的“现查流程.md”。本程序离线，不访问个人文件或提交订单。
"""
import argparse
from datetime import date, datetime
from decimal import Decimal, DecimalException
import json
from pathlib import Path
import re
import runpy
import sys
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
check = runpy.run_path(str(HERE / "check.py"))
money, compare, CN = (check[k] for k in ("money", "compare", "CN"))
MAX_LEN = 65536
PLATFORMS = ("美团", "淘宝闪购", "京东外卖", "品牌外送")
RECEIPT_DAY = r"(?:美团|已)回查\s*(\d{8})\s*的领取记录，未新领。"
SUMMARY = r"权益包共\s*(\d{1,3})\s*张，其中标明外卖的有\s*(\d{1,3})\s*张。"
NUMBER = r"(\d{1,5}(?:\.\d{1,2})?)"
DAY = r"(\d{4}-\d\d-\d\d)"
COUPON = re.compile(r"[^0-9\n]{0,25}外卖[^\n]{0,40}?\s+满\s*" + NUMBER +
                    r"\s*(?:元)?减\s*" + NUMBER + r"\s*元\s+" + DAY + r"\s*至\s*" + DAY)
PRIVATE = re.compile(r"账号|地址|收货|校区|宿舍|手机号|门牌|订单号|验证码|回查|已领|我[的有]|"
                     r"cookie|token|http|://|#小程序|@|[0-9]{7,}|[a-zA-Z0-9_-]{20,}", re.I)


def yuan(value):
    return f"{money(value):.2f}".rstrip("0").rstrip(".")


def label(floor, cut):
    return f"满{yuan(floor)}减{yuan(cut)}"


def receipt(raw, day):
    """Only the masked, read-only query format is accepted. Never echo the original."""
    raw = raw.replace("\u3000", " ")
    lines = [x.strip() for x in raw.splitlines() if x.strip()]
    days = re.findall("^" + RECEIPT_DAY + "$", "\n".join(lines), re.M)
    counts = re.findall("^" + SUMMARY + "$", "\n".join(lines), re.M)
    if (len(days) != 1 or len(counts) != 1 or len(raw) > MAX_LEN
            or re.search("有差异|不一致|回查失败|校验失败", raw)):
        raise ValueError("未识别到单笔已核验的回查摘要")
    issued = datetime.strptime(days[0], "%Y%m%d").date()
    total, food = map(int, counts[0])
    if issued > day or not 0 <= food <= total <= 100:
        raise ValueError("回查日期或数量异常")
    valid, seen = [], 0
    for text in lines:
        m = COUPON.fullmatch(text)
        if not m:
            continue
        seen += 1
        floor, discount = money(m[1]), money(m[2])
        start, end = date.fromisoformat(m[3]), date.fromisoformat(m[4])
        if not discount or start > end:
            raise ValueError("券面或起止日异常")
        if start <= day <= end:
            valid.append({"min": floor, "off": discount, "name": label(floor, discount),
                          "end": end.isoformat()})
    if food != seen:
        raise ValueError("外卖券条数不符，不用于估价")
    return issued, sorted(valid, key=lambda c: (c["min"], -c["off"]))


def public_text(value, max_length=100):
    if (not isinstance(value, str) or not value.strip() or not value.isprintable()
            or len(value) > max_length or PRIVATE.search(value)):
        raise ValueError("仅接受无个人信息的公开短文本")
    return value.strip()


def public_url(value):
    url = urlsplit(value)
    if (url.scheme != "https" or url.netloc != url.hostname or url.query or url.fragment
            or url.hostname in ("localhost", "t.cn", "url.cn", "bit.ly")
            or len(value) > 240 or not value.isascii() or not value.isprintable()
            or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", url.netloc)
            or not re.fullmatch(r"[/A-Za-z0-9._-]*", url.path)
            or re.search(r"token|callback|oauth|login|private|invite|shareid|session|cookie", value, re.I)):
        raise ValueError("只列无个人参数的公开HTTPS来源")
    return value


def keys(d, required, extra=""):
    if (not isinstance(d, dict) or set(required.split()) - d.keys()
            or d.keys() - set((required + " " + extra).split())):
        raise ValueError("请检查公开资料字段")


def basket(row):
    keys(row, "name goods shop red support delivery packing total posted", "eligible extra")
    name = public_text(row["name"], 68)
    goods, shop, red, support = (money(row[k]) for k in ("goods", "shop", "red", "support"))
    money(row.get("eligible", goods))
    if "extra" in row:
        extra = row["extra"]
        keys(extra, "name price")
        public_text(extra["name"], 25)
        if not 0 < money(extra["price"]) < goods:
            raise ValueError("可去掉的配餐金额不合理")
    fees = {k: None if row[k] is None else money(row[k]) for k in ("delivery", "packing")}
    # goods already reflects SKU discounts. Never subtract the list-price saving again.
    offer = {"name": name, "items": goods, "cut": shop + red + support, **fees}
    result = compare({"channel": "delivery", "basis": "example", "offers": [offer]})["offers"][0]
    if "cost" not in result:
        if row["total"] is not None:
            raise ValueError("明细缺费不能验证截图总额")
        return None
    if money(result["cost"]) != money(row["total"]):
        raise ValueError("明细与截图应付不同，请查漏项或重复减免")
    return money(result["cost"])


def audit(brief, now):
    keys(brief, "subject platform checked route sources offers", "tip until")
    public_text(brief["subject"], 40)
    public_text(brief["route"], 170)
    if "tip" in brief:
        public_text(brief["tip"], 170)
    if brief["platform"] not in PLATFORMS:
        raise ValueError("请分平台核对")
    when = check["instant"](brief["checked"])
    if when.date() != now.date() or when > now or len(brief["checked"]) <= 10:
        raise ValueError("资料未在北京时间今天核查")
    if "until" in brief and now > check["instant"](brief["until"], True):
        raise ValueError("本条路线已经失效")
    links, rows = brief["sources"], brief["offers"]
    if (not isinstance(links, list) or not 1 <= len(links) <= 4
            or not isinstance(rows, list) or len(rows) > 8):
        raise ValueError("需1至4个公开来源和不超过8个同需求套餐")
    for url in links:
        public_url(url)
    for row in rows:
        posted = check["instant"](row["posted"])
        if posted > when or posted.date() != when.date() or len(row["posted"]) <= 10:
            raise ValueError("样单未在本次核查当天发布")
    return [basket(r) for r in rows]


def shared(brief, now):
    totals = audit(brief, now)
    day = f"{now.month}月{now.day}日周{'一二三四五六日'[now.weekday()]}"
    site = brief["platform"] + ("外送" if brief["platform"] == "美团" else "")
    out = [f"{day}｜{brief['subject']} · {site}", brief["route"]]
    for row, total in zip(brief["offers"], totals):
        if total is None:
            out.append(f"{row['name']}｜费用缺失，暂不报到手价。")
            continue
        parts = [f"餐品{yuan(row['goods'])}"]
        for key, title in [("shop", "店券"), ("red", "红包"), ("support", "津贴")]:
            if money(row[key]):
                parts.append(f"−{title}{yuan(row[key])}")
        parts += [f"+打包{yuan(row['packing'])}", f"+配送{yuan(row['delivery'])}"]
        out.append(f"{row['name']}｜{''.join(parts)}＝{yuan(total)}元。")
    if brief["offers"]:
        out.append("按公开样单复算。各自领券，门店、配送和叠加看本人结算页。")
    else:
        out.append("未核实同条件的含费样单，暂不报价格。")
    if brief.get("tip"):
        out.append(brief["tip"])
    return "\n".join(out + list(dict.fromkeys(brief["sources"])))


def conditionals(row, results, support, cards):
    """Change one assumption at a time. Do not rank these as observed offers."""
    out = []
    winner = results[0]
    due = money(winner["含费预估"])
    if 0 < support <= due:
        out.append(f"若本单也实际叠减{yuan(support)}元津贴，变为{yuan(due - support)}元。")
        for item in results[1:]:
            other = money(item["含费预估"])
            if item["红包"] != "不用红包" and 0 <= other - support < due:
                out.append(f"若只有{item['红包']}能叠这笔津贴，"
                           f"则付{yuan(other - support)}元，比当前不叠加省{yuan(due - other + support)}元。")
    if "extra" in row:
        price, name = money(row["extra"]["price"]), row["extra"]["name"]
        threshold = next((c["min"] for c in cards if c["name"] == winner["红包"]), Decimal(0))
        remaining = money(row["goods"]) - price - money(row["shop"]) - money(winner["红包减免"])
        if money(row.get("eligible", row["goods"])) - price >= threshold and remaining >= 0:
            out.append(f"若去掉{name}后仍满足门槛，且店券和费用不变，"
                       f"不加津贴是{yuan(due-price)}元" +
                       (f"，再减{yuan(support)}元则为{yuan(due-price-support)}元"
                        if 0 < support <= due-price else "") + "。")
        out.append(f"只有加{name}多减的钱超过{yuan(price)}元及新增费用，才值得加。")
    higher = [c for c in cards if c["min"] > money(row.get("eligible", row["goods"]))
              and c["off"] > money(winner["红包减免"])]
    if higher:
        next_card = higher[0]
        gap = next_card["min"] - money(row.get("eligible", row["goods"]))
        gain = next_card["off"] - money(winner["红包减免"])
        if gap >= gain:
            diff = "多花" + yuan(gap - gain) + "元" if gap > gain else "花费不变"
            out.append(f"假设每加1元全额计入门槛，其他条件不变，凑到{next_card['name']}"
                       f"要加{yuan(gap)}元、只多减{yuan(gain)}元，{diff}。")
        else:
            out.append(f"换到{next_card['name']}还差{yuan(gap)}元计券额。"
                       f"含额外费用和损失的优惠，加购成本低于{yuan(gain)}元才省钱。")
    return out


def private_quote(brief, raw, now):
    totals = audit(brief, now)
    if brief["platform"] != "美团" or not brief["offers"]:
        raise ValueError("只接受美团同需求餐品样单，不自动匹配指定活动券")
    issued, cards = receipt(raw, now.date())
    out = [f"仅本人｜{brief['subject']}｜{issued.isoformat()}这笔美团回查中，"
           f"有{len(cards)}张外卖券在标注日期内。"]
    out.extend(c["name"] + "，至" + c["end"] for c in cards)
    out.append("回查仅证明曾发放。剩余状态、参与门店和优惠叠加待核。")
    if not cards:
        return "\n".join(out + [brief["route"], "这笔记录没有日期内的外卖券，未计算个人价。"])
    evaluate = runpy.run_path(str(HERE.parents[1] / "meituan-local/scripts/menu_quote.py"))["evaluate"]
    out.append("假设店券和费用不变，撤掉样单红包及津贴，再单独试每张券。"
               "未提供平台计券额时假设按折后餐品、扣店券前计。")
    support = max((money(row["support"]) for row, total in zip(brief["offers"], totals)
                   if total is not None), default=Decimal(0))
    leaders = []
    for row, observed in zip(brief["offers"], totals):
        if observed is None:
            out.append(f"{row['name']}费用待核，不参与排序。")
            continue
        base = dict(name=row["name"], amount=money(row["goods"]) - money(row["shop"]),
                    eligible=money(row.get("eligible", row["goods"])),
                    packing=row["packing"], delivery=row["delivery"])
        options = evaluate({"base": base, "coupons": [
            {k: c[k] for k in ("name", "min", "off")} for c in cards]})
        results = options["各可用优惠中较低的组合"]
        if not results:
            continue
        out.append(f"{row['name']}｜" + "，".join(
            f"{r['红包']}时{yuan(r['含费预估'])}元" for r in results))
        winner = results[0]
        out.extend(conditionals(row, results, support, cards))
        if "eligible" not in row and money(row["shop"]):
            after = base["amount"]
            alternative = next((r for r in results if r["红包"] == "不用红包"
                or any(c["name"] == r["红包"] and c["min"] <= after for c in cards)), None)
            if alternative and alternative["红包"] != winner["红包"]:
                out.append(f"若平台按扣店券后{yuan(after)}元计门槛，则先试"
                           f"{alternative['红包']}，津贴前是{yuan(alternative['含费预估'])}元。")
        leaders.append((money(winner["含费预估"]), row["name"], winner["红包"]))
    if leaders:
        least, name, card = min(leaders, key=lambda x: x[0])
        out.append(f"只比样单原组合、暂不算津贴，先试{name}，{card}时含费约{yuan(least)}元。"
                   "津贴按结算页实际新增抵扣另减。")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", help="Agent本次核过的公开证据JSON路径")
    parser.add_argument("--personal", action="store_true", help="仅本人，管道传query输出")
    args = parser.parse_args()
    try:
        with open(args.brief, encoding="utf-8-sig") as f:
            raw = f.read(MAX_LEN + 1)
        if len(raw) > MAX_LEN:
            raise ValueError("资料过长")
        brief = json.loads(raw, parse_float=Decimal)
        now = datetime.now(CN)
        if args.personal:
            if sys.stdin.isatty():
                raise ValueError("请从已验证的本机客户端管道读取回查信息")
            out = private_quote(brief, sys.stdin.read(MAX_LEN + 1), now)
        else:
            out = shared(brief, now)
        print(out)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, DecimalException) as exc:
        sys.exit("本次未出价，请核实证据。" + (str(exc) if type(exc) is ValueError and not str(exc).isascii() else ""))


if __name__ == "__main__":
    main()
