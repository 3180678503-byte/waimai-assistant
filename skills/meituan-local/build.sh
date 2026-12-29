#!/bin/bash
# Local build only. No account access, no global package installation.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
root="$PWD"
src="$root/本机封装源码"
target="$root/美团领券.app"
[[ "$(uname -s)" == Darwin ]] || { echo "需要macOS。" >&2; exit 1; }
[[ ! -e "$target" && ! -L "$target" && ! -e packets.sha256 && ! -L packets.sha256 ]] || {
    echo "已有应用或校验清单。请在新的源码目录构建，保留原件。" >&2; exit 1; }
py="${PYTHON:-python3}"
py="$("$py" -ISB -c 'import sys; assert sys.version_info >= (3,11), "Python 3.11+ required"; print(sys.executable)')"
xcrun --find swiftc >/dev/null
tmp="$(mktemp -d "$(/usr/bin/getconf DARWIN_USER_TEMP_DIR)waimai-build.XXXXXXXX")"
trap 'rm -rf -- "$tmp"' EXIT
app="$tmp/美团领券.app"
mkdir -p "$app/Contents/MacOS"
cp "$src"/{pack,bridge,transport,receipt}.py "$tmp/"
cp "$src/Info.plist" "$app/Contents/Info.plist"
echo '下载并校验美团官方工具及Python依赖…'
/usr/bin/curl --proto '=https' --proto-redir '=https' -fsSL --retry 2 --connect-timeout 15 --max-time 90 \
    https://s3plus.meituan.net/skillhubportal/meituan-coupon.zip -o "$tmp/meituan-coupon.zip"
"$py" -Im pip --isolated --disable-pip-version-check --no-input install --quiet --require-hashes \
    --index-url https://pypi.org/simple --target "$tmp/deps" --no-deps --only-binary=:all: \
    --no-compile --no-cache-dir -r "$src/requirements.lock"
"$py" -ISB "$tmp/pack.py"
echo '编译并进行本机签名…'
xcrun swiftc -O "$src"/{main,Panel,Vault,Runtime}.swift "$tmp/Embedded.swift" \
    -framework AppKit -framework Security -o "$app/Contents/MacOS/packets"
/usr/bin/codesign --sign - --timestamp=none "$app"
/usr/bin/codesign --verify --strict "$app"
"$app/Contents/MacOS/packets" preflight
# Check the exact files again after moving to the destination. Some file
# providers add FinderInfo to the package directory after a successful build.
(cd "$tmp" && /usr/bin/shasum -a 256 './美团领券.app/Contents/MacOS/packets' \
    './美团领券.app/Contents/Info.plist' './美团领券.app/Contents/_CodeSignature/CodeResources' > manifest)
mv -n "$app" "$target"
test ! -e "$app"
/usr/bin/codesign --verify "$target"
/usr/bin/shasum -a 256 -c "$tmp/manifest"
(set -o noclobber; cat "$tmp/manifest" > packets.sha256)
echo '完成。双击本目录的「美团领券.app」即可选择操作。'
