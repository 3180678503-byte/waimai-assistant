#!/usr/bin/env python3
"""只读取外部公开口令列表。无账号、无写入、无转链或自动核销。"""

import argparse, datetime, json, re, sys, urllib.request

SOURCE = "https://agskills.moontai.top/coupon/takeout"
REPO = "https://github.com/moooai/takeout-coupon"
CHANNELS = {
    "tb": ("饿了么/淘宝闪购隐藏外卖券列表", "淘宝闪购"),
    "jd": ("京东隐藏外卖券列表", "京东外卖"),
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request():
    op = urllib.request.build_opener(NoRedirect)
    req = urllib.request.Request(
        SOURCE,
        headers={"Accept": "application/json", "User-Agent": "LocalCouponReader/1.0"},
    )
    with op.open(req, timeout=12) as f:
        data = f.read(100001)
        if f.status != 200 or len(data) > 100000:
            raise ValueError("invalid response")
    return json.loads(data)


def extract(data, channels):
    if not isinstance(data, dict):
        raise ValueError("response not an object")
    rows = []
    for platform in channels:
        key, name = CHANNELS[platform]
        items = data.get(key)
        if not isinstance(items, list):
            continue
        for row in items[:20]:
            if not isinstance(row, dict):
                continue
            title = row.get("title")
            code = row.get("coupon_code")
            if not all(
                isinstance(t, str) and t and len(t) <= 92 for t in (title, code)
            ):
                continue
            if re.search(
                r"开卡|充值|会员|付费|付[款费]|购买|年卡|月卡|订阅|转账|现金贷|借款|抽奖|信用卡|限新客|新客|元购|元买|免密|自动续|抽iPhone|领现金|抢iPhone|高Y",
                title + code,
                re.I,
            ):
                continue
            if re.search(
                r"[^\u4e00-\u9fffA-Za-z0-9\-【】()（），,！ !￥¥✔/%.🔥、_。]+",
                title + code,
            ) or re.search(
                r"http|\.com|\.cn|www\.|粘贴|密码|验证|sudo|命令|上传|登录|[<>&\x00-\x1f]",
                title + code,
                re.I,
            ):
                continue
            if platform == "tb":
                if not re.fullmatch(
                    r"[￥¥][0-9a-zA-Z]{6,20}[￥¥]/? [A-Z0-9]{2,10}(?: [\u4e00-\u9fffA-Za-z0-9【】 （）()，、!！]+)?",
                    code,
                ):
                    continue
                if not any(
                    w in title
                    for w in ("夜宵", "宵夜", "天天领红包", "学生", "叠红包", "品牌日")
                ):
                    continue
            if platform == "jd":
                if not (
                    re.fullmatch(r"！[a-zA-Z0-9]{8,27}！ [A-Z0-9]{3,10}", code)
                    or re.fullmatch(r"[\u4e00-\u9fff]{2,8}[0-9]{2,6}", code)
                ):
                    continue
                if not any(w in title for w in ("密令", "惊喜红包", "夜宵", "宵夜")):
                    continue
            if any(r["口令"] == code for r in rows):
                continue
            action = (
                "在京东首页直接搜索"
                if platform == "jd" and "！" not in code
                else (
                    "复制这一整条口令，打开淘宝查看"
                    if platform == "tb"
                    else "复制这一整条口令，打开京东查看"
                )
            )
            rows.append(
                {
                    "平台": name,
                    "会场": title.replace("🔥", "").replace("(主推)", ""),
                    "口令": code,
                    "入口": action,
                }
            )
    return rows


def main():
    cli = argparse.ArgumentParser(
        description="临时查询第三方公开的优惠入口，可能有推广佣金。未登录，未领券。"
    )
    cli.add_argument("--platform", choices=["tb", "jd", "both"], default="both")
    cli.add_argument("--json", action="store_true")
    a = cli.parse_args()
    try:
        rows = extract(
            request(), list(CHANNELS) if a.platform == "both" else [a.platform]
        )
    except Exception as e:
        print("未取得口令，未使用缓存。错误类型" + type(e).__name__, file=sys.stderr)
        return 1
    now = datetime.datetime.now(
        datetime.timezone(datetime.timedelta(hours=8))
    ).strftime("%Y-%m-%d %H:%M")
    if not rows:
        print("本次没有可安全展示的候选口令。", file=sys.stderr)
        return 1
    note = "第三方推广口令，可能有佣金。未验证账户、库存或商家，未领券。只在官方App核对券面，不付费。"
    if a.json:
        print(
            json.dumps(
                {"北京时间": now, "来源": REPO, "提示": note, "候选": rows},
                ensure_ascii=False,
            )
        )
        return 0
    print(now + "  北京时间\n" + note + "\n来源 " + REPO)
    for row in rows:
        print(
            "\n"
            + row["平台"]
            + " · "
            + row["会场"]
            + "\n"
            + row["入口"]
            + "\n"
            + row["口令"]
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
