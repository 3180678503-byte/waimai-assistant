#!/usr/bin/env python3
"""复核本次查询的候选单。使用Python 3.9+，从标准输入读JSON，不联网。
在同一次输入中只放同一份需求、同一渠道类型、依据相同的方案。例如

{"channel":"delivery","basis":"example","offers":[
  {"name":"不加购","items":19,"delivery":0,"packing":0},
  {"name":"加一份","items":21,"threshold":20,"eligible":21,"cut":3.5,
   "delivery":0,"packing":0}
]}

channel 为 delivery 或 pickup。basis 为 checkout（实际结算）、estimate（按规则推算）
或 example（假设）。at 为核销北京时间，缺省为当前时间。claim_at 是领取时间，缺省与
at 相同。若今天领明天用，分别传入两个含时分的ISO时间。
每项可选 channel、claim 和 use（各为[起,止]，ISO日期或含时间的日期，含端点，
日期结束含当日全天，null为不限）、dates（指定核销日数组）、owned（已有券跳过领取期）。
规则含多个时段时各拆成一项。输入前自行确认活动、资格、商品、叠加与渠道。

实际结算只填 total（含各项费用的应付），不再减券。其余用 items（本单餐品小计，
含加购、已扣原有可保留的优惠），cut 只填尚未扣除的本次折扣。换券时先撤销旧券。
有门槛同时填 threshold 和 eligible（平台认定的达标金额）。delivery、packing 未填时
表示未知，自取的配送费视为零。outside 是本单另外支出的购券或开卡费用，默认零。
钱数以元输入，最多两位小数。无报价时可只校验日期。输出仅比较已完整计价的方案。
"""
import json
import sys
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation

CN = timezone(timedelta(hours=8))
ZERO = Decimal("0")
CHANNELS = ("delivery", "pickup")


def instant(raw, end=False):
    if not isinstance(raw, str):
        raise ValueError("日期须为ISO格式")
    if len(raw) == 10:
        return datetime.combine(date.fromisoformat(raw), time.max if end else time.min, CN)
    value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return value.astimezone(CN) if value.tzinfo else value.replace(tzinfo=CN)


def money(value):
    try:
        n = Decimal(str(value))
        if not n.is_finite() or n < 0 or n > 10000000 or n != n.quantize(Decimal("0.01")):
            raise ValueError
    except (ValueError, InvalidOperation):
        raise ValueError("金额须为非负元数，最多两位小数") from None
    return n


def fmt(n):
    return f"{n:.2f}"


def blocked(row, now, channel, claim_at):
    service = row.get("channel", channel)
    if service not in CHANNELS or type(row.get("owned", False)) is not bool:
        raise ValueError("请检查channel和owned")
    if service != channel:
        return "渠道不同"
    for field, title in (("claim", "领取"), ("use", "核销")):
        if field not in row or (field == "claim" and row.get("owned")):
            continue
        window = row[field]
        if not isinstance(window, list) or len(window) != 2:
            raise ValueError(f"{field}需要起止两项")
        lo, hi = window
        start = instant(lo) if lo is not None else None
        stop = instant(hi, True) if hi is not None else None
        if start and stop and start > stop:
            raise ValueError(f"{field}起止颠倒")
        when = claim_at if field == "claim" else now
        if start and when < start:
            return title + "未开始"
        if stop and when > stop:
            return title + "已结束"
    if "dates" in row:
        if not isinstance(row["dates"], list):
            raise ValueError("dates应为日期数组")
        if now.date() not in {date.fromisoformat(d) for d in row["dates"]}:
            return "不在指定核销日"
    return None


def price(row, channel, basis):
    outside = money(row.get("outside", 0))
    if "total" in row:
        if any(k in row for k in ("items", "delivery", "packing", "cut", "threshold", "eligible")):
            raise ValueError("total已含券和费用，不能再填分项")
        return {"cost": fmt(money(row["total"]) + outside)}
    if basis == "checkout":
        raise ValueError("结算实价必须填total")
    if "items" not in row:
        return {"skip": "尚无报价"}
    if "threshold" in row:
        if row.get("eligible") is None:
            return {"skip": "门槛口径或达标金额待核"}
        gap = money(row["threshold"]) - money(row["eligible"])
        if gap > ZERO:
            return {"skip": "未达门槛", "gap": fmt(gap)}
    elif "eligible" in row:
        raise ValueError("填eligible时须指定threshold")
    amount = money(row["items"]) - money(row.get("cut", 0)) + outside
    if amount < outside:
        raise ValueError("优惠超过餐品小计，请核对抵扣上限")
    missing = []
    for field in ("delivery", "packing"):
        if channel == "pickup" and field == "delivery":
            if row.get(field) is not None and money(row[field]) != ZERO:
                raise ValueError("自取不应填非零配送费")
        elif row.get(field) is None:
            missing.append(field)
        else:
            amount += money(row[field])
    if missing:
        return {"known": fmt(amount), "extra_unknown": missing}
    return {"cost": fmt(amount)}


def compare(data):
    if not isinstance(data, dict) or set(data) - {"channel", "basis", "offers", "at", "claim_at"}:
        raise ValueError("请检查顶层字段，参考--help")
    channel, basis, rows = data["channel"], data["basis"], data["offers"]
    if channel not in CHANNELS or basis not in ("checkout", "estimate", "example"):
        raise ValueError("请指定有效的channel和basis")
    if not isinstance(rows, list) or not rows:
        raise ValueError("offers需要非空数组")
    now = instant(data["at"]) if "at" in data else datetime.now(CN)
    claim_at = instant(data["claim_at"]) if "claim_at" in data else now
    if claim_at > now:
        raise ValueError("领取时间晚于核销时间")
    results = []
    allowed = {"name", "channel", "owned", "claim", "use", "dates", "threshold",
               "eligible", "items", "cut", "total", "outside", "delivery", "packing"}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not row["name"].strip():
            raise ValueError("每项报价都需要name")
        unknown = set(row) - allowed
        if unknown:
            raise ValueError(f"无法识别的报价字段 {sorted(unknown)}")
        reason = blocked(row, now, channel, claim_at)
        values = {"skip": reason} if reason else price(row, channel, basis)
        results.append({"name": row["name"], **values})
    full = [r for r in results if "cost" in r]
    if len(full) >= 2:
        cheapest = min(Decimal(r["cost"]) for r in full)
        for r in full:
            r["above_lowest_complete"] = fmt(Decimal(r["cost"]) - cheapest)
    return {"at": now.isoformat(timespec="seconds"), "claim_at": claim_at.isoformat(timespec="seconds"), "channel": channel,
            "basis": basis, "offers": results}


if __name__ == "__main__":
    if sys.argv[1:] in (["--help"], ["-h"]):
        print(__doc__)
    else:
        try:
            if sys.argv[1:]:
                raise ValueError("请通过标准输入传JSON，或使用--help")
            request = json.load(sys.stdin, parse_float=Decimal)
            print(json.dumps(compare(request), ensure_ascii=False, indent=2))
        except (KeyError, ValueError, TypeError, OverflowError, InvalidOperation) as exc:
            sys.exit(f"无法核算，请检查输入。{exc}")
