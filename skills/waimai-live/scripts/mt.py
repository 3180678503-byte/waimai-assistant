#!/usr/bin/env python3
"""Interactive, single-user Mac launcher. Does not install a global Skill."""

import argparse, datetime, hashlib, io, os, shutil, stat, subprocess, sys, tempfile, urllib.request, zipfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
PACKAGE = "https://s3plus.meituan.net/skillhubportal/meituan-coupon.zip"
VERIFIED = "92adf268feb706c464e1de82808f6ea00b9df7cfd8ca857c432f78b8aa3e014c"
REQUIRED = (
    "auth.py",
    "issue.py",
    "query.py",
    "common.py",
    "skill_cache_cli.py",
    "config.json",
)


def out(*args):
    print(*args, flush=True)


def tmp_base():
    path = Path(
        subprocess.check_output(
            ["/usr/bin/getconf", "DARWIN_USER_TEMP_DIR"], text=True
        ).strip()
    ).resolve()
    if (
        not str(path).startswith("/private/var/folders/")
        or not path.is_dir()
        or path.stat().st_uid != os.getuid()
    ):
        raise RuntimeError("无法验证Mac的本地私有临时目录，已停止。")
    return path


def day():
    return datetime.datetime.now(
        datetime.timezone(datetime.timedelta(hours=8))
    ).strftime("%Y%m%d")


def marker(folder):
    return folder / ("waimai-meituan-claim-" + day() + ".date")


def unpack(raw, dest):
    if hashlib.sha256(raw).hexdigest() != VERIFIED:
        raise RuntimeError("美团下载包与已核版本不同，请先核查新版再用。未登录或领券。")
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as f:
        for name in REQUIRED:
            member = f.getinfo("meituan-coupon/scripts/" + name)
            if member.file_size > 512000 or stat.S_ISLNK(member.external_attr >> 16):
                raise RuntimeError("官方包文件异常。")
            (dest / name).write_bytes(f.read(member))


def prepare(root):
    (root / "runtime").mkdir()
    home = root / "private"
    home.mkdir()
    env = {
        "HOME": str(home),
        "TMPDIR": str(home),
        "UV_CACHE_DIR": str(home / "uv"),
        "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        "TZ": "Asia/Shanghai",
        "LANG": "en_US.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PIP_NO_CACHE_DIR": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
    }
    full = shutil.which("swiftc", path=env["PATH"])
    if not full:
        raise RuntimeError("需要本机Swift命令行工具。")
    for src in ("redpacket.py", "receipt.py", "request.swift"):
        (root / src).write_bytes((SOURCE / src).read_bytes())
    out("正在核对美团官方下载包和本机依赖…")
    with urllib.request.urlopen(PACKAGE, timeout=14) as response:
        if response.url != PACKAGE:
            raise RuntimeError("官方下载地址发生变化。")
        unpack(response.read(1024 * 1024 + 1), root / "redpacket" / "scripts")
    uv = shutil.which("uv", path=env["PATH"])
    dest = root / "py"
    py = str(dest / "bin" / "python3")

    def step(cmd, limit):
        return subprocess.run(
            cmd,
            env=env,
            cwd=root,
            check=True,
            timeout=limit,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    packages = ["httpx==0.28.1", "certifi>=2025.1.31", "urllib3>=2.2,<3"]
    if uv:
        step(
            [
                uv,
                "venv",
                "--no-config",
                "--no-python-downloads",
                "--python",
                sys.executable,
                str(dest),
            ],
            38,
        )
        step(
            [
                uv,
                "pip",
                "install",
                "--no-config",
                "--python",
                py,
                "--only-binary",
                ":all:",
                *packages,
            ],
            80,
        )
    else:
        step([sys.executable, "-Im", "venv", str(dest)], 55)
        step(
            [
                py,
                "-Im",
                "pip",
                "install",
                "--isolated",
                "--only-binary=:all:",
                *packages,
            ],
            110,
        )
    step(
        [
            full,
            "-module-cache-path",
            str(home / "swift-cache"),
            "request.swift",
            "-o",
            "runtime/secure_sms",
        ],
        110,
    )
    return py, env


def main():
    parser = argparse.ArgumentParser(
        description="美团官方红包助手本机连接。默认只检查环境。"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--check", action="store_true", help="检查安装、依赖和空会话，不登录"
    )
    group.add_argument(
        "--claim",
        action="store_true",
        help="打开本机登录和授权窗口，领一次免费券并回查",
    )
    args = parser.parse_args()
    if sys.platform != "darwin" or sys.version_info < (3, 10):
        raise RuntimeError("此入口使用macOS、Python 3.10以上和Swift。")
    os.umask(0o077)
    parent = tmp_base()
    flag = marker(parent)
    if args.claim and flag.exists():
        out("今天已尝试领取，请在美团「我的 → 红包卡券」核对，不重复发送短信或发券。")
        return
    if args.claim:
        out("请在本机窗口阅读美团协议，亲自决定是否发送短信。关闭窗口即取消。")
    with tempfile.TemporaryDirectory(prefix="waimai-check-", dir=parent) as temp:
        root = Path(temp)
        py, env = prepare(root)
        env["COUPON_CLAIM_GUARD"] = str(flag)
        proc = subprocess.run(
            [py, "-IB", "redpacket.py"] + ([] if args.claim else ["--preflight"]),
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            timeout=1030,
        )
        if proc.returncode:
            raise RuntimeError("本机检查或登录流程未完成。")
        if not args.claim:
            out("环境检查已结束。没有发送短信、领取优惠券或下单。")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        out("已中止。")
        sys.exit(1)
    except RuntimeError as e:
        out(str(e))
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        out("本机依赖或编译检查未通过，执行程序为", Path(e.cmd[0]).name, "，未继续。")
        sys.exit(1)
    except Exception as e:
        out(
            "执行未完成。错误类型",
            type(e).__name__,
            "。请核查网络和环境，勿重复请求发券。",
        )
        sys.exit(1)
