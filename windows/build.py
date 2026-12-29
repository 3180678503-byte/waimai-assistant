"""Build a local Windows desktop client using the same verified payload as macOS."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "skills/meituan-local/本机封装源码"
OUTPUT = HERE.parent / "dist/windows"
URL = "https://s3plus.meituan.net/skillhubportal/meituan-coupon.zip"


def prepare():
    with tempfile.TemporaryDirectory(prefix="waimai-build-") as folder:
        temp = Path(folder)
        for name in ("bridge.py", "receipt.py", "transport.py", "pack.py"):
            shutil.copyfile(SOURCE / name, temp / name)
        subprocess.run([
            "curl.exe", "--proto", "=https", "--proto-redir", "=https", "-fsSL",
            "--retry", "2", "--connect-timeout", "15", "--max-time", "90",
            URL, "-o", temp / "meituan-coupon.zip",
        ], check=True)
        subprocess.run([
            sys.executable, "-Im", "pip", "--isolated", "--disable-pip-version-check",
            "--no-input", "install", "--quiet", "--require-hashes", "--no-deps",
            "--index-url", "https://pypi.org/simple", "--target", temp / "deps",
            "--only-binary=:all:", "--no-compile", "--no-cache-dir",
            "-r", SOURCE / "requirements.lock",
        ], check=True)
        subprocess.run([sys.executable, "-ISB", temp / "pack.py", "--windows"], check=True)
        (HERE / "obj").mkdir(exist_ok=True)
        for name in ("tools.zip", "runtime.json"):
            shutil.copyfile(temp / name, HERE / "obj" / name)


def build():
    if sys.platform != "win32" or sys.version_info < (3, 11):
        raise SystemExit("需要 Windows 和 Python 3.11 或更高版本。")
    if not shutil.which("dotnet") or not shutil.which("curl.exe"):
        raise SystemExit("请安装 .NET 10 SDK，并确认系统有 curl.exe。")
    print("正在准备美团官方工具和固定版本依赖…", flush=True)
    prepare()
    subprocess.run(["dotnet", "publish", HERE / "Waimai.csproj", "-c", "Release",
                    "-o", OUTPUT, "--no-self-contained", "-p:DebugType=None"], check=True)
    subprocess.run(["dotnet", OUTPUT / "Waimai.dll", "preflight"], check=True)
    print("自检通过。启动文件", OUTPUT / "Waimai.exe")


if __name__ == "__main__":
    build()
