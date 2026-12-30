# Windows 外卖省钱助手

在 Windows 上安装 Python 3.11 或更新版本（含 pip，`python` 可用）、.NET 10 SDK 和系统自带的 `curl.exe`。下载整份仓库，双击根目录的「启动外卖助手.cmd」。首次本机构建需要访问美团官方发布地址与 PyPI，不需要登录。也可以从仓库根目录用 PowerShell 构建和启动。

```powershell
python -ISB -X utf8 windows/build.py
.\dist\windows\Waimai.exe
```

更新源码或 Python 后，请先关闭窗口、确认变更来源，再重新构建。程序依赖本次构建采用的 Python 解释器及 .NET 10 桌面运行时。请保留整个输出目录，不要只移动 exe。项目不分发预编译程序，Windows 本机构建没有发布者签名。

## 日常使用

1. 「环境自检」只检查工具、证书和空缓存，无法确认账号是否可用。
2. 选择「首次授权或续期」。阅读协议、输入本人手机号，勾选同意后才会发起短信请求。需要美团安全验证时由本人在浏览器完成，再回到窗口填写验证码。有效授权会直接复用。
3. 「领今日免费券」只尝试申请一次美团当日免费权益包，可能包含非外卖券。申请前会远程校验登录，按北京时间保留当日记录。23:59 暂停新申请。超时、失败或回执不明时请直接在美团核对，勿切换设备补领。
4. 「回查最近一次」仅核对当前授权保存的最近一笔回执。「移除本机授权」经确认后删除登录和回执，保留防重日期。不会注销美团账号或撤销已到手的券。
5. 「小程序券」仅检查本人粘贴的[活动入口](../docs/活动链接.md)。不读取聊天记录。微信专属券需要在原卡片中核实并领取。侧栏的攻略和试算使用本地网页，不读取授权。

## 结构和本机数据

- WPF 窗口负责交互。`CouponService.cs` 管理授权、查询、每日一次的申请以及回执展示。`Provider.cs` 通过匿名管道调用与 Mac 版共用的 [Python 封装](../skills/meituan-local/本机封装源码/来源与校验.md)。两个平台使用同一个发布包哈希和依赖清单。
- `LocalStore.cs` 在 `%LOCALAPPDATA%\WaimaiAssistant` 下使用 [Windows DPAPI](https://learn.microsoft.com/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) 的当前用户范围加密保存授权、脱敏手机号和最近回执。请使用个人 Windows 账户。同一账户下运行的程序仍可能访问本机数据。
- 运行时校验解释器和内置压缩包，官方工具只在独立的临时工作目录中处理缓存。正常结束会清理，异常退出遗留的工作目录在下次取得独占锁后清理。手机号、验证码和令牌不作为命令行参数。不要分享工作目录、卡片原文、登录链接或本机数据目录。
- 美团工具见[官方项目](https://github.com/Meituan-Open-Platform/meituan-coupon)和[服务规则](https://open-pepper.meituan.com/eds/rules/meituan-coupon-skill-service-rule.html)。美团建议使用中国大陆已备案的安全大模型。登录与领券由本人发起，客户端不下单、不付款、不定时运行。

## 无账号验证

从仓库根目录执行。测试使用临时目录和模拟回执，不申请短信或权益包。

```powershell
dotnet run --project tests/windows -c Release
dotnet .\dist\windows\Waimai.dll preflight
python -ISB tests/test_core.py
python -ISB tests/test_offers.py
node tests/test_web.cjs
```

桌面窗口和命令行共享运行锁，请先关闭窗口再运行命令行。本人明确要求时可将 `preflight` 替换为 `status`（检查登录）、`query`（回查）或 `claim`（申请当日券包）。授权和删除凭证只能在窗口中操作。
