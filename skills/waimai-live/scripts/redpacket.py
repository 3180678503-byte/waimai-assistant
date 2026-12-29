"""Run one Meituan red packet voucher session through published CLI scripts."""

import sys, tempfile, os, re, hashlib, json, subprocess, signal
import datetime as dt
from pathlib import Path
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from receipt import check as compare_receipt

ROOT = Path(__file__).resolve().parent
R = ROOT / "runtime"
SCRIPT = ROOT / "redpacket" / "scripts"
os.umask(0o077)
FILES = {
    "auth.py": "380f424d3e2a662bffb950bf48e556b3a403210a6c86d3aa6800c76d6c3a4846",
    "common.py": "fbc9955139e8229428da0085c9d04161a028046a145191191dfb4ae8d1b097b3",
    "issue.py": "f9fd1f6189cf7c9ffbbe397427f8f6bdb9f1f48e92ea77469ab675d77d00028b",
    "query.py": "b130d5b8e73771691e9207dd1d11fce81d8ed2b6f6e5aeb76d322aa2091ae81f",
    "skill_cache_cli.py": "3a19afce29cd0a742829d175388f57ddefb065a2158fda6a49f86a1a5241f2ed",
    "config.json": "3058bd9adb9c858f5f3287e57ccc9fbba47f025d74a2165030e5aacb9b7ea094",
}


def tell(*args):
    labels = {
        "OPEN_INPUT": "本机验证窗口已打开",
        "CANCELED_BEFORE_SMS": "已取消，未发送短信",
        "SMS_SENT": "美团已发送短信，请在本机窗口验证",
        "VERIFICATION_CANCELED": "已取消验证",
        "REMOTE_LOGIN_VERIFIED": "美团已确认登录",
        "NOT_COMPLETED": "未完成",
        "LOCAL_AUTH_CLOSED": "本次临时会话已关闭",
        "PROCESS_STOPPED": "会话已停止",
        "CHECKED_EMPTY_SESSION": "已检查临时登录环境",
        "phone": "请输入手机号",
        "code": "请输入验证码",
        "challenge": "请完成美团安全验证",
    }
    print(*(labels.get(a, a) if isinstance(a, str) else a for a in args), flush=True)


def clean(text):
    return re.sub(
        r"https?://\S+|[0-9]{7,}|[A-Za-z0-9_=-]{18,}|[\x00-\x1f]", "", str(text or "")
    )[:65]


def dialog(kind, note=""):
    read, write = os.pipe()
    try:
        try:
            p = subprocess.Popen(
                [str(R / "secure_sms"), str(write), kind],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                pass_fds=[write],
            )
        finally:
            os.close(write)
        if kind in ("phone", "code", "challenge"):
            tell("OPEN_INPUT", kind)
        try:
            p.communicate(
                (note + "\n").encode(), timeout=605 if kind == "phone" else 189
            )
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            return None
        if p.returncode != 0:
            return None
        return os.read(read, 200).decode()
    finally:
        os.close(read)


def vendor(env, filename, *args):
    if filename not in ("auth.py", "query.py", "issue.py"):
        raise ValueError("CLI not supported")
    runner = 'import sys,runpy,os,json;sys.path.insert(0,os.getcwd());sys.argv=json.loads(sys.stdin.buffer.read());runpy.run_path(sys.argv[0],run_name="__main__")'
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-I", "-c", runner],
            input=json.dumps([filename, *args]).encode(),
            env=env,
            cwd=SCRIPT,
            timeout=60,
            capture_output=True,
        )
        return json.loads(result.stdout.decode().strip())
    except Exception as ex:
        return {"success": False, "error": type(ex).__name__}


def err(stage, obj):
    code = obj.get("code")
    name = obj.get("error", "")
    if not re.fullmatch(r"[A-Za-z_]{2,55}", str(name)):
        name = "UNAVAILABLE"
    if not str(code).isdigit():
        code = None
    reasons = {
        4009: "活动已结束",
        4010: "美团提示今日已领取，勿重复操作",
        4011: "活动额度已发完",
        20002: "短信发送过，请稍后再试",
        20003: "验证码错误或过期",
        20004: "手机号没有注册美团",
        20006: "短信次数已达上限",
        20007: "短信额度已用尽",
        20010: "请在美团官方页面完成验证",
        21015: "该场景正在限流，不重复请求",
    }
    tell(
        "NOT_COMPLETED",
        stage,
        code,
        name,
        reasons.get(code, "请核实本次状态，不自动重复操作"),
    )
    return None


SHOW = [
    "name",
    "discount_amount",
    "use_condition",
    "valid_start",
    "valid_end",
    "issue_time",
]


def summarize(c):
    return {k: clean(c.get(k)) for k in SHOW}


def now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y%m%d")


def session(env, precheck=False):
    def auth(*args):
        return vendor(env, "auth.py", *args)

    policy = auth("terms-check")
    previous = auth("token-verify")
    if (
        policy.get("terms_accepted") is not False
        or previous.get("valid") is not False
        or previous.get("reason") != "no_token"
    ):
        return err("CLEAN_SESSION", policy if not policy.get("success") else previous)
    tell("CHECKED_EMPTY_SESSION", now())
    if precheck:
        return True
    phone = dialog("phone")
    if not phone or not re.fullmatch(r"1[3-9][0-9]{9}", phone):
        tell("CANCELED_BEFORE_SMS")
        return
    accepted = auth("terms-accept")
    if (
        accepted.get("terms_accepted") is not True
        or auth("terms-check").get("terms_accepted") is not True
    ):
        return err("NO_CONSENT", accepted)
    sms = auth("send-sms", "--phone", phone)
    if sms.get("code") == 20010 and sms.get("redirect_url"):
        if dialog("challenge", sms["redirect_url"]) != "open":
            return err("NEED_SECURITY_CHECK", sms)
    elif sms.get("success") is not True:
        return err("SMS_NOT_SENT", sms)
    else:
        tell("SMS_SENT")
    code = dialog("code")
    if not code or not re.fullmatch(r"[0-9]{6}", code):
        tell("VERIFICATION_CANCELED")
        return
    res = auth("verify", "--phone", phone, "--code", code)
    del code, phone
    if res.get("success") is not True:
        return err("SMS_NOT_VERIFIED", res)
    check = auth("token-verify")
    if not (
        check.get("valid") is True
        and check.get("check_mode") == "remote"
        and check.get("user_token")
        and check.get("user_token") == res.get("user_token")
        and check.get("phone_masked") == res.get("phone_masked")
        and res.get("phone_masked")
    ):
        return err("SESSION_NOT_VERIFIED", check)
    tell("REMOTE_LOGIN_VERIFIED")
    params = ["--token", check["user_token"], "--phone-masked", check["phone_masked"]]
    del res, check
    day = now()
    # The only local reminder is a date, stored outside the credential cache.
    guard = os.environ.get("COUPON_CLAIM_GUARD")
    if guard:
        if Path(guard).name != "waimai-meituan-claim-" + day + ".date":
            tell("已跨过午夜，停止本次领取。")
            return
        try:
            with open(guard, "x", encoding="utf-8") as fh:
                fh.write(day + "\n")
        except FileExistsError:
            tell("今日已尝试过发券，已停止。")
            return
    resp = vendor(env, "issue.py", *params)
    if not (resp.get("success") is True and resp.get("code") == 0):
        return err("ISSUE", resp)
    rows = resp.get("coupons", [])
    if not isinstance(rows, list) or resp.get("coupon_count") != len(rows):
        return err("BAD_RECEIPT", resp)
    if not rows:
        tell("本次没有收到成功发放的券。")
        return
    tell(
        "官方发券回执共",
        len(rows),
        "张。券面能否在目标门店使用，请以去使用和结算页为准。",
    )
    for row in sorted(rows, key=lambda r: 0 if "外卖" in str(r.get("name", "")) else 1):
        c = summarize(row)
        tell(
            " · ".join(
                [
                    c["name"],
                    (c["discount_amount"] + "元")
                    if c["discount_amount"]
                    else "减免未标明",
                    c["use_condition"],
                    c["valid_start"] + " 至 " + c["valid_end"],
                ]
            )
        )
    q = vendor(env, "query.py", *params, "--dates", day)
    report = compare_receipt(resp, q)
    tell("今日官方回查", "  ".join(k + " " + v for k, v in report.items()))
    if report.get("逐张券面") != "相符" or report.get("券编号及券面对应") != "相符":
        tell("未逐张确认全部字段。请在美团「我的 → 红包卡券」核对，勿重复领取。")


def run(precheck=False):
    for filename, digest in FILES.items():
        if hashlib.sha256((SCRIPT / filename).read_bytes()).hexdigest() != digest:
            raise RuntimeError("mismatch")
    with tempfile.TemporaryDirectory(dir=R, prefix="packet-") as path:
        env = {
            "HOME": path,
            "TMPDIR": path,
            "PATH": str(Path(sys.executable).parent) + ":/usr/bin:/bin:/usr/sbin:/sbin",
            "TZ": "Asia/Shanghai",
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "SKILL_CACHE_WORKSPACE": str(Path(path) / "cache"),
            "SKILL_CACHE_PYTHON": sys.executable,
            "LANG": "en_US.UTF-8",
        }
        if precheck:
            if session(env, True) is not True:
                raise RuntimeError("failed login preflight")
        else:
            session(env, False)


if __name__ == "__main__":
    try:

        def stop(*args):
            raise SystemExit(1)

        for sig in [signal.SIGINT, signal.SIGHUP, signal.SIGTERM]:
            signal.signal(sig, stop)
        run("--preflight" in sys.argv)
    except Exception as ex:
        tell("PROCESS_STOPPED", type(ex).__name__)
        sys.exit(1)
    finally:
        tell("LOCAL_AUTH_CLOSED")
