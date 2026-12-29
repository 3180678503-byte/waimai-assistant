using System.IO;
using System.Text;
using System.Text.Json;
using System.Windows;
using Waimai;

// The only real provider calls are offline checks using a disposable directory.
internal static class Program
{
    [STAThread]
    static void Main()
    {
        var dir = Directory.CreateTempSubdirectory("waimai-tests-");
        try
        {
            Check(dir.FullName).GetAwaiter().GetResult();
            var app = new Application();
            var service = new CouponService(new FakeProvider(), new LocalStore(dir.FullName), TimeProvider.System);
            var main = new MainWindow(service, _ => throw new Exception("Unexpected link check"));
            var mini = new MiniWindow(_ => throw new Exception("Unexpected link check"));
            Assert(main.Dashboard.Visibility == Visibility.Visible && main.AuthPanel.Visibility == Visibility.Collapsed);
            Assert(mini.OpenButton.Visibility == Visibility.Collapsed && mini.CopyButton.Visibility == Visibility.Collapsed);
            main.Close();
            mini.Close();
            app.Shutdown();
            Console.WriteLine("Windows offline checks passed.");
        }
        finally { dir.Delete(true); }
    }

    static void Assert(bool ok)
    {
        if (!ok) throw new Exception("Assertion failed");
    }

    static async Task Reject(Func<Task> action)
    {
        try { await action(); }
        catch (LocalError) { return; }
        throw new Exception("Expected operation to be rejected");
    }

    static async Task Check(string directory)
    {
        var store = new LocalStore(directory);
        using var handle = store.Acquire();
        await Reject(() => { using var duplicate = store.Acquire(); return Task.CompletedTask; });
        var provider = new Provider(directory);
        Assert((await provider.Send(new { op = "preflight" })).State == "ready");
        Assert((await provider.CheckLink("#小程序://美团/TEST")).ShortCode != null);
        Assert((await provider.CheckLink("pages/web?url=https%3A%2F%2Fm.meituan.com%2F")).Url == "https://m.meituan.com/");
        Assert((await provider.CheckLink("https://example.com")).Url == null);
        Assert(!Directory.EnumerateDirectories(directory).Any() && store.Read() == null);
        Assert(CouponService.ValidateLink("https://verify.meituan.com/").Host == "verify.meituan.com");
        foreach (var u in new[] { "http://meituan.com", "https://meituan.com.invalid", "https://bad@meituan.com", "file:///c:/" })
            await Reject(() => Task.FromResult(CouponService.ValidateLink(u)));

        var fake = new FakeProvider();
        var clock = new TestClock();
        var sut = new CouponService(fake, store, clock);
        await Reject(() => sut.Claim());
        await Reject(() => sut.SendCode("13900000001", false));
        Assert(fake.Calls.Count == 0);
        Assert(await sut.NeedsLogin());
        await sut.SendCode("13900000001", true);
        await Reject(() => sut.Verify("1"));
        await sut.Verify("123456");
        Assert(!await sut.NeedsLogin());
        Assert(!Encoding.UTF8.GetString(File.ReadAllBytes(Path.Combine(directory, "account.bin"))).Contains("test-token"));
        Assert(!fake.Calls.Contains("issue"));
        Assert((await sut.Claim()).Contains("外卖券"));
        Assert((await sut.Claim()).Contains("跳过发券"));
        Assert(fake.Calls.Count(name => name == "issue") == 1 && fake.Calls.Last() == "query");
        clock.Utc = new DateTimeOffset(2026, 12, 31, 15, 59, 10, TimeSpan.Zero);
        await Reject(() => sut.Claim());
        Assert(!store.Attempted("20261231"));
        clock.Utc = clock.Utc.AddMinutes(1);
        fake.IssueFailure = true;
        await Reject(() => sut.Claim());
        Assert(store.Attempted("20270101"));
        Assert((await sut.Claim()).Contains("跳过发券"));
        sut.Forget();
        Assert(store.Read() == null && store.Attempted("20270101"));
        await sut.SendCode("13900000001", true);
        clock.Utc = clock.Utc.AddMinutes(4);
        await Reject(() => sut.Verify("123456"));
        await sut.SendCode("13900000001", true);
        await sut.Verify("123456");
        Assert((await sut.Claim()).Contains("跳过发券"));
        Assert(fake.Calls.Count(name => name == "issue") == 2);
    }

    sealed class TestClock : TimeProvider
    {
        public DateTimeOffset Utc = new(2026, 12, 30, 1, 0, 0, TimeSpan.Zero);
        public override DateTimeOffset GetUtcNow() => Utc;
    }

    sealed class FakeProvider : IProvider
    {
        public List<string> Calls { get; } = [];
        public bool IssueFailure { get; set; }
        public Task<Reply> Send(object request)
        {
            var data = JsonSerializer.SerializeToElement(request);
            var op = data.GetProperty("op").GetString()!;
            Calls.Add(op);
            var auth = JsonSerializer.SerializeToElement(new { user_token = "test-token" });
            var ledger = JsonSerializer.SerializeToElement(new { coupon = "test-receipt" });
            return Task.FromResult<Reply>(op switch
            {
                "preflight" => new("ready"), "status" => new("verified"),
                "sms" => new("sent", Auth: auth), "verify" => new("verified", Auth: auth),
                "issue" when IssueFailure => new("network"),
                "issue" when data.GetProperty("reserved").GetBoolean() =>
                    new("issued", Ledger: ledger, Total: 1, Rows: ["外卖券"]),
                "query" => new("history", Total: 1, Rows: ["外卖券"]),
                _ => throw new Exception("Unexpected operation")
            });
        }
    }
}
