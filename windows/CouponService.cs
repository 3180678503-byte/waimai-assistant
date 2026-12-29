using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace Waimai;

internal sealed class LocalError(string message) : Exception(message);

internal sealed class CouponService(IProvider provider, LocalStore store, TimeProvider clock)
{
    private DateTimeOffset Now => clock.GetUtcNow().ToOffset(TimeSpan.FromHours(8));
    private static string Day(DateTimeOffset time) => time.ToString("yyyyMMdd", CultureInfo.InvariantCulture);
    private bool Blocked(Account account, string day) =>
        store.Attempted(day) || string.CompareOrdinal(account.LastAttempt, day) >= 0;

    private static void Require(Reply reply, params string[] allowed)
    {
        if (allowed.Contains(reply.State)) return;
        string reason = reply.State switch
        {
            "expired" => "登录已失效，请选择「首次授权或续期」。",
            "network" => "未能连接美团，请检查网络。原授权已保留。",
            "duplicate" => "本机已有今天的回执，请回查最近一次。",
            _ => reply.Code switch
            {
                4009 => "活动已结束。", 4010 => "美团提示今天已领。", 4011 => "当日额度已用完。",
                20001 => "短信暂不可用。", 20002 => "已有验证码，未重复发送。",
                20003 => "验证码有误或已过期。", 20004 => "手机号未注册美团。",
                20005 => "请重新授权。", 20006 or 20007 => "短信额度已用完。",
                20010 => "需要本人完成美团安全验证。", 21015 => "美团暂时限制了请求。",
                > 0 and <= 99999 => $"美团返回错误码 {reply.Code}。",
                _ => reply.Stage switch
                {
                    "receipt" => "回执不完整，请在美团红包卡券中核对。",
                    "date" => "临近或已经跨过午夜，已停止领取。",
                    "permission" => "未确认服务协议。", "sms" => "未确认发出短信。",
                    "verify" => "验证码未通过核验。", "remote" => "未能确认登录。",
                    "preflight" => "本机工具未通过自检。", "query" => "未能回查领取记录。",
                    _ => "操作结果未确认。"
                }
            }
        };
        throw new LocalError(reason + "未自动重试。");
    }

    public async Task<string> Check()
    {
        Require(await provider.Send(new { op = "preflight" }), "ready");
        return "本机工具自检通过。未读取授权、发送短信或领券。";
    }

    public async Task<bool> NeedsLogin()
    {
        if (store.Read() is Account account)
        {
            var reply = await provider.Send(new { op = "status", auth = account.Auth });
            if (reply.State == "verified") return false;
            Require(reply, "expired");
        }
        await Check();
        return true;
    }

    // The pending login lives only in memory, until cancellation or timeout.
    private (string Phone, JsonElement Auth, DateTimeOffset Until)? pending;
    public void CancelLogin() => pending = null;

    public async Task<Uri?> SendCode(string phone, bool consent)
    {
        if (!consent || !Regex.IsMatch(phone, @"\A1[3-9][0-9]{9}\z"))
            throw new LocalError("请填写 11 位美团绑定手机号，并阅读和同意协议。");
        if (pending != null) throw new LocalError("请先完成本次验证。");
        var result = await provider.Send(new { op = "sms", phone, consent });
        Require(result, "sent", "challenge");
        if (result.Auth is not { ValueKind: JsonValueKind.Object } auth)
            throw new LocalError("短信会话未建立。");
        var challenge = result.State == "challenge" ? ValidateLink(result.Url) : null;
        pending = (phone, auth, Now.AddMinutes(3));
        return challenge;
    }

    internal static Uri ValidateLink(string? url)
    {
        if (Uri.TryCreate(url, UriKind.Absolute, out var uri)
            && uri.Scheme == "https" && uri.Port == 443 && uri.UserInfo.Length == 0
            && (uri.IdnHost is "meituan.com" or "dpurl.cn"
                || uri.IdnHost.EndsWith(".meituan.com", StringComparison.OrdinalIgnoreCase)))
            return uri;
        throw new LocalError("验证网址未通过检查，已停止。");
    }

    public async Task Verify(string code)
    {
        if (pending is not { } session || Now >= session.Until)
        {
            CancelLogin();
            throw new LocalError("验证已超时，请取消后重新授权。");
        }
        if (!Regex.IsMatch(code, @"\A[0-9]{6}\z"))
            throw new LocalError("请填写 6 位短信验证码。");
        var reply = await provider.Send(new { op = "verify", phone = session.Phone, auth = session.Auth, code });
        Require(reply, "verified");
        if (reply.Auth is not { ValueKind: JsonValueKind.Object } auth)
            throw new LocalError("美团未返回有效授权。");
        CancelLogin();
        // A renewed session may belong to a different account. Never transfer its predecessor's ledger.
        store.Save(new Account(auth, store.Read()?.LastAttempt ?? ""));
    }

    public void Forget()
    {
        CancelLogin();
        store.Forget();
    }

    private async Task<Account> Verified()
    {
        var account = store.Read() ?? throw new LocalError("请先选择「首次授权或续期」。本次没有发送短信或领券。");
        Require(await provider.Send(new { op = "status", auth = account.Auth }), "verified");
        return account;
    }

    public async Task<string> Status()
    {
        var account = await Verified();
        var date = Day(Now);
        var note = Blocked(account, date) ? "今天已有申请记录，不会重复领券。" : "本机今天尚未尝试领取。";
        return $"美团登录有效。北京时间 {date}，{note}" +
            (account.ReceiptDay is null ? "" : $"\n最近可回查日期为 {account.ReceiptDay}。");
    }

    public async Task<string> History() => await Query(await Verified());

    private async Task<string> Query(Account account)
    {
        if (account.Ledger == null || account.ReceiptDay == null)
            return "本机没有可回查的领取记录。未重新领券。";
        var reply = await provider.Send(new { op = "query", auth = account.Auth,
            ledger = account.Ledger, date = account.ReceiptDay });
        Require(reply, "history", "noRecord");
        return reply.State == "noRecord" ? "未找到本机这一笔回执。" :
            $"已回查 {account.ReceiptDay} 的领取记录，未新领。\n" + Display(reply);
    }

    public async Task<string> Claim()
    {
        var day = Day(Now);
        var account = await Verified();
        if (Blocked(account, day))
            return "今天已尝试申请，已跳过发券。\n" + (account.ReceiptDay == day
                ? await Query(account) : "没有今天的回执，请在美团「我的 → 红包卡券」核实。");
        if (Day(Now.AddMinutes(1)) != day)
            throw new LocalError("临近北京时间零点，已停止领取。");
        // Commit first, including when the network fails or the process is interrupted.
        store.Reserve(day);
        account = account with { LastAttempt = day };
        store.Save(account);
        var result = await provider.Send(new { op = "issue", auth = account.Auth,
            date = day, reserved = true, ledger = account.Ledger });
        Require(result, "issued", "repeat");
        var title = result.State == "issued" ? "美团已返回本次领取回执。" : "美团返回既有回执，未计为新增。";
        if (result.Ledger is { ValueKind: JsonValueKind.Object } ledger && ledger.EnumerateObject().Any())
            store.Save(account with { Ledger = ledger, ReceiptDay = day });
        else title += "缺少可回查记录，已保留防重标记。";
        return title + "\n" + Display(result);
    }

    private static string Display(Reply result)
    {
        if (result.Total is not (>= 0 and <= 100) || result.Rows is null || result.Rows.Length > result.Total)
            throw new LocalError("回执格式待核实，请在美团查看。");
        var lines = new List<string> { $"权益包共 {result.Total} 张，其中标明外卖的有 {result.Rows.Length} 张。" };
        lines.AddRange(result.Rows.Where(line => line.Length <= 128
            && !Regex.IsMatch(line, @"[a-zA-Z@:/\r\n]|[0-9]{7,}")));
        if (result.Comparison is { } check)
        {
            string[] fields = ["同一笔领取记录", "总数", "逐张券面", "券编号及券面对应", "回查"];
            lines.AddRange(fields.Where(check.ContainsKey).Select(key => key + "　" + check[key]));
        }
        if (result.FoodMatch is bool matches && result.Rows.Length > 0)
            lines.Add(matches ? "外卖券面与回查一致。" : "外卖券面与回查有差异，请到美团核对。");
        lines.Add("是否可用及实付金额以美团结算页为准。");
        return string.Join("\n", lines);
    }
}
