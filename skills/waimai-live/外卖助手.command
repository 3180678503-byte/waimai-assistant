#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
printf '\n外卖助手    ·    个人试用\n\n1  检查美团接入，不登录\n2  美团本人验证并领一次免费券包\n3  实时查淘宝闪购、京东外卖的推广口令\n0  退出\n\n'
read -r -p '请选择数字，直接回车退出  ' choice
case "$choice" in
  1) python3 -IB scripts/mt.py --check || true ;;
  2) python3 -IB scripts/mt.py --claim || true ;;
  3) python3 -IB scripts/public.py || true ;;
  *) exit 0 ;;
esac
printf '\n'
read -r -p '按回车关闭  ' ignored || true
