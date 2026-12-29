"""分别核对兑换记录、数量、金额与日期。输入输出只在本机内存中使用。"""

from collections import Counter
from decimal import Decimal, InvalidOperation
from datetime import date
import re, unicodedata


def field(v):
    if v is None:
        return ""
    return unicodedata.normalize("NFKC", str(v)).strip()


def money(v):
    try:
        d = Decimal(field(v).removesuffix("元"))
        if (
            d.is_finite()
            and 0 <= d <= 99999
            and d * 100 == (d * 100).to_integral_value()
        ):
            return int(d * 100)
    except (InvalidOperation, ValueError, OverflowError):
        pass
    return None


def threshold(s):
    t = re.sub(r"\s+", "", field(s))
    if t in ("无门槛", "无门槛可用"):
        return 0
    m = re.fullmatch(r"满([0-9]+(?:\.[0-9]+)?)元(?:可用)?", t)
    return money(m[1]) if m else None


def date_ok(x):
    try:
        return str(date.fromisoformat(field(x)))
    except ValueError:
        return None


def describe(row):
    return (
        field(row.get("name")) or None,
        money(row.get("discount_amount")),
        threshold(row.get("use_condition")),
        date_ok(row.get("valid_start")),
        date_ok(row.get("valid_end")),
    )


def compare(a, b):
    if not a or not b:
        return "缺少记录"
    if any(v in (None, "", "-") for values in (a, b) for row in values for v in row):
        return "字段不全"
    return "相符" if Counter(a) == Counter(b) else "有差异"


def check(reply, history):
    rows = reply.get("coupons") or []
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        return {"发券回执": "格式异常"}
    if (
        reply.get("code") != 0
        or reply.get("success") is not True
        or not rows
        or reply.get("coupon_count") != len(rows)
    ):
        return {"发券回执": "未确认"}
    out = {"发券回执": str(len(rows)) + "张"}
    if history.get("success") is not True or history.get("code") != 0:
        out["回查"] = "失败"
        return out
    receipt = reply.get("redeem_code")
    records = history.get("records") or []
    matched = (
        [
            r
            for r in records
            if isinstance(r, dict) and receipt and r.get("redeem_code") == receipt
        ]
        if isinstance(records, list)
        else []
    )
    if len(matched) != 1:
        out["同一笔领取记录"] = "未唯一匹配"
        return out
    out["同一笔领取记录"] = "已匹配"
    found = matched[0].get("coupons") or []
    if not isinstance(found, list) or not all(isinstance(r, dict) for r in found):
        out["回查"] = "格式异常"
        return out
    out["总数"] = (
        "相符"
        if matched[0].get("coupon_count") == len(found) == len(rows)
        else "有差异"
    )
    a, b = ([describe(r) for r in group] for group in (rows, found))
    for n, key in enumerate(("券名", "面额", "使用门槛", "开始日期", "截止日期")):
        out[key] = compare([(v[n],) for v in a], [(v[n],) for v in b])
    out["逐张券面"] = compare(a, b)
    a_ids, b_ids = ([field(r.get("user_equity_id")) for r in g] for g in (rows, found))
    if not a_ids or not b_ids or any(not i or i in ("0", "-") for i in a_ids + b_ids):
        out["券编号"] = "字段不全"
    elif len(a_ids) != len(set(a_ids)) or len(b_ids) != len(set(b_ids)):
        out["券编号"] = "未唯一匹配"
    else:
        out["券编号"] = compare([(i,) for i in a_ids], [(i,) for i in b_ids])
        out["券编号及券面对应"] = compare(
            [(i, *v) for i, v in zip(a_ids, a)], [(i, *v) for i, v in zip(b_ids, b)]
        )
    return out
