#!/usr/bin/env python3
"""检查一条美团活动入口。只读标准输入，不联网、不登录、不领取、不保存原文。"""
import argparse
import json
import re
import sys
from urllib.parse import unquote, urlsplit

CARD = re.compile(r'<pagepath(?:\s[^>]*)?>(.*?)</pagepath\s*>', re.I | re.S)
ATTR = re.compile(r'''\bdata-miniprogram-path\s*=\s*(["'])(.*?)\1''', re.I | re.S)
SHORT = re.compile(r'(?:#小程序://[^/\s]+/(?:[^/\s]+/)?|mp://)[\w-]+')
FIELD = {'webviewurl', 'weburl', 'h5url', 'url', 'targeturl', 'webview_url', 'h5_url'}
PRIVATE = re.compile(r'(?i)(?:\b|[_?&;])(?:\w*token|cookies?|session\w*|user_?id|uid|sid|open_?id|union_?id|mobile|phone|auth\w*|password|ticket|sign(?:ature)?|code|address|latitude|longitude)\s*=')

def unpack(value):
    value = value.strip()
    if value.startswith('<![CDATA[') and value.endswith(']]>'):
        value = value[9:-3].strip()
    # Only XML/HTML escaping is relevant. Never interpret parts of query
    # parameter names (e.g. &notices) as named HTML entities.
    return value.replace('&amp;', '&').replace('&#38;', '&').replace('&#x26;', '&')

def paths(text):
    # 仅取卡片的页面路径。正文中的头像、下载地址和卡片通用链接都不是活动页。
    cards = CARD.findall(text) + [m[1] for m in ATTR.findall(text)]
    if cards:
        return [unpack(c) for c in cards]
    if re.search(r'<(?:msg|appmsg|weappinfo)\b',text,re.I):
        return []
    if text.startswith('{'):
        try:
            obj = json.loads(text)
        except (ValueError, RecursionError):
            return []
        if isinstance(obj,dict):
            nested = obj.get('data')
            return [v for d in (obj,nested) if isinstance(d,dict) for k,v in d.items()
                    if k.lower() in {'path','page','pagepath','page_path','小程序路径'} and isinstance(v,str)]
    if SHORT.search(text):
        return []
    return [text] if '<' not in text else []

def layers(s):
    for _ in range(4):
        yield s
        u = unquote(s, errors='replace')
        if u == s:
            return
        s = u

def candidate(p):
    # 从外向内拆分，防止把嵌套网址中的编码分隔符当成上层参数。
    for item in layers(p):
        if item.lower().startswith(('https://','http://')):
            yield item
            return
        if '?' not in item:
            continue
        for pair in item.split('?',1)[1].split('#',1)[0].split('&'):
            key, sep, raw = pair.partition('=')
            if not sep or unquote(key).lower() not in FIELD:
                continue
            for decoded in layers(raw):
                if decoded.lower().startswith(('https://','http://')):
                    yield decoded
                    break
        return

def allowed(url):
    if (re.search(r'[\s\x00-\x1f\x7f\\<>"]',url) or re.search(r'%(?![a-fA-F\d]{2})',url)
            or any(re.search(r'[\r\n\x00]', s) for s in layers(url))):
        return False
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ''
        return (parsed.scheme == 'https' and parsed.username is None and parsed.password is None
                and parsed.port in (None,443) and parsed.netloc.isascii()
                and re.fullmatch(r'(?:[a-z0-9-]+\.)*meituan\.com',host) is not None)
    except ValueError:
        return False

def check(text, reveal=False):
    text=text.strip()
    if len(SHORT.findall(text)) > 1:
        return {'状态':'多条路径，请一次提供一张卡片'}
    roots=paths(text)
    seen=list(dict.fromkeys(u for path in roots for u in candidate(path)))
    if len(seen)>1 or len(set(roots))>1:
        return {'状态':'多条路径，请一次提供一张卡片'}
    if not seen:
        if SHORT.search(text) and not roots:
            return {'状态':'仅有微信短链，需要同页小程序卡片或完整页面路径'}
        if roots and ('pages/' in roots[0] or '?' in roots[0]):
            return {'状态':'已有页面路径，未发现内嵌网页'}
        return {'状态':'没有识别到可检查的美团活动地址'}
    link=seen[0]
    if not allowed(link):
        return {'状态':'地址不是可核验的美团HTTPS链接'}
    out={'状态':'找到候选网页，尚未核实活动及资格','域名':urlsplit(link).hostname}
    if any(PRIVATE.search(s) or re.search(r'(?<!\d)1[3-9]\d{9}(?!\d)', s) for s in layers(link)):
        out['提醒']='可能含个人参数，已隐藏完整地址'
    elif reveal:
        out['网址']=link
    return out


def inspect_entry(text):
    """Return only a user-confirmable entry, never a card body or a guessed URL."""
    if len(text.encode("utf-8")) > 262144:
        return {"message": "内容超过 256 KB，请一次只粘贴一张卡片。"}
    text = text.strip()
    result = check(text, reveal=True)
    status = result["状态"]
    if "提醒" in result:
        return {"message": result["提醒"] + "。请从微信里的原卡片进入活动。"}
    if "网址" in result:
        url = result["网址"]
        # Do not offer one-click actions for nested redirects or ambiguous encodings.
        decoded = list(layers(url))[-1]
        if len(url) > 4096 or re.search(r'(?i)//|%[0-9A-F]{2}|[\x00-\x1f\\]', decoded[8:]):
            return {"message": "链接含跳转或复杂编码，请在微信内核对原活动页面。"}
        return {"message": "找到美团候选网页 " + result["域名"] +
                "。打开前请核对来源，进入后再确认券名、有效期和领取资格。", "url": url}
    if status.startswith("仅有微信短链"):
        steps = ("这是微信小程序分享码。请在微信打开原卡片，或把分享码发到自己的文件传输助手，再点开活动。"
                 "核对免费领取条件，领到后从券面点「去使用」。")
        if (text.startswith("#小程序://") and SHORT.fullmatch(text) and len(text) <= 256
                and not re.search(r'[\x00-\x1f\\<>&=?#]', text[1:])
                and not re.search(r'1[3-9]\d{9}', text)):
            return {"message": steps, "shortCode": text}
        return {"message": steps}
    if status.startswith("已有页面路径"):
        return {"message": "这是小程序原生路径，没有可直接打开的网页。请回到微信原卡片，"
                "在活动页领取后查看「我的 → 红包卡券」，再从「去使用」选店。"}
    return {"message": status + "。请使用分享码、原始页面路径或单张卡片。"}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__,epilog='输入一条小程序分享码、卡片XML、页面路径或带path的JSON。按Control-D结束输入。')
    parser.add_argument('--show-url',action='store_true',help='在本机显示候选网页地址。请勿公开分享含个人参数的原始网址。')
    args=parser.parse_args()
    raw=sys.stdin.buffer.read(262145)
    if len(raw)>262144:
        parser.error('请只输入一条卡片或路径，大小不超过256 KB')
    print(json.dumps(check(raw.decode('utf-8-sig','replace'),args.show_url),ensure_ascii=False))
