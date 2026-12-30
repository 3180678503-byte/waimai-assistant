using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Threading;

namespace Waimai;

public partial class MainWindow : Window
{
    private readonly CouponService service;
    private readonly DispatcherTimer timer = new();
    private bool busy;

    internal MainWindow(CouponService service, Func<string, Task<Entry>> checkLink)
    {
        this.service = service;
        InitializeComponent();
        MaxHeight = SystemParameters.WorkArea.Height;
        GuideButton.Click += (_, _) => Open(Path.Combine(AppContext.BaseDirectory, "web", "外卖攻略生成器.html"));
        CalculatorButton.Click += (_, _) => Open(Path.Combine(AppContext.BaseDirectory, "skills",
            "meituan-local", "群友版", "麦当劳凑单试算.html"));
        MiniButton.Click += (_, _) => new MiniWindow(checkLink) { Owner = this }.ShowDialog();
        RulesButton.Click += (_, _) => Open("https://open-pepper.meituan.com/eds/rules/meituan-coupon-skill-service-rule.html");
        TermsButton.Click += (_, _) => Open("https://rules-center.meituan.com/rule-detail/4/1");
        PrivacyButton.Click += (_, _) => Open("https://rules-center.meituan.com/m/detail/guize/2");
        CheckButton.Click += async (_, _) => await Run(async () => Output.Text = await service.Check());
        StatusButton.Click += async (_, _) => await Run(() => WithAccount(service.Status));
        QueryButton.Click += async (_, _) => await Run(() => WithAccount(service.History));
        ClaimButton.Click += async (_, _) => await Run(() => WithAccount(service.Claim));
        ForgetButton.Click += async (_, _) =>
        {
            if (!Confirm("移除本机授权？", "将删除当前 Windows 用户保存的登录和回查记录。保留当日防重标记，不影响美团账号或已领的券。")) return;
            await Run(() =>
            {
                service.Forget();
                StatusText.Text = "未授权";
                Output.Text = "本机授权及回查记录已移除。";
                return Task.CompletedTask;
            });
        };
        AuthorizeButton.Click += async (_, _) => await Run(StartLogin);
        ContinueButton.Click += async (_, _) => await Run(ContinueLogin);
        CancelButton.Click += (_, _) => EndLogin("已取消验证，未新增授权。");
        timer.Tick += (_, _) => EndLogin("验证已超时，请重新选择「首次授权或续期」。");
        Closing += (_, e) => e.Cancel = busy;
        Closed += (_, _) => { timer.Stop(); service.CancelLogin(); };
    }

    private bool Confirm(string title, string text) => MessageBox.Show(this, text, title,
        MessageBoxButton.OKCancel, MessageBoxImage.Question, MessageBoxResult.Cancel) == MessageBoxResult.OK;

    private bool Open(string target)
    {
        try
        {
            Process.Start(new ProcessStartInfo(target) { UseShellExecute = true });
            return true;
        }
        catch
        {
            MessageBox.Show(this, "打开失败，请检查浏览器和文件路径。", "外卖省钱助手");
            return false;
        }
    }

    private async Task WithAccount(Func<Task<string>> operation)
    {
        Output.Text = await operation();
        StatusText.Text = "登录有效";
    }

    private async Task Run(Func<Task> action)
    {
        if (busy) return;
        busy = true;
        timer.Stop();
        Dashboard.IsEnabled = AuthPanel.IsEnabled = false;
        var message = AuthPanel.IsVisible ? AuthHint : Output;
        message.Text = "正在处理，请稍候…";
        try { await action(); }
        catch (Exception e)
        {
            message.Text = Program.Message(e);
            if (message == Output) StatusText.Text = "待核实";
        }
        finally
        {
            busy = false;
            Dashboard.IsEnabled = AuthPanel.IsEnabled = true;
            if (AuthPanel.IsVisible)
            {
                timer.Interval = TimeSpan.FromMinutes(CodePanel.IsVisible ? 3 : 12);
                timer.Start();
                (CodePanel.IsVisible ? CodeInput : PhoneInput).Focus();
            }
            else Output.BringIntoView();
        }
    }

    private async Task StartLogin()
    {
        if (!await service.NeedsLogin())
        {
            StatusText.Text = "登录有效";
            Output.Text = "现有授权有效，未发送短信或领券。";
            return;
        }
        Dashboard.Visibility = CodePanel.Visibility = Visibility.Collapsed;
        AuthPanel.Visibility = PhonePanel.Visibility = Visibility.Visible;
        ContinueButton.Content = "同意并发送验证码";
        AuthHint.Text = "请阅读协议并输入本人绑定的手机号。";
    }

    private async Task ContinueLogin()
    {
        if (PhonePanel.IsVisible)
        {
            var link = await service.SendCode(PhoneInput.Password, Consent.IsChecked == true);
            PhoneInput.Clear();
            if (link != null && (!Confirm("美团要求本人验证", $"是否打开 {link.IdnHost} 的验证页？完成后请返回此窗口。")
                || !Open(link.AbsoluteUri)))
            {
                EndLogin("已停止验证。");
                return;
            }
            PhonePanel.Visibility = Visibility.Collapsed;
            CodePanel.Visibility = Visibility.Visible;
            ContinueButton.Content = "验证并保存在本机";
            AuthHint.Text = "请在本机输入刚收到的验证码。";
            return;
        }
        try { await service.Verify(CodeInput.Password); }
        finally { CodeInput.Clear(); }
        StatusText.Text = "登录有效";
        EndLogin("美团已验证登录，本机已加密保存授权。本次未领券。");
    }

    private void EndLogin(string message)
    {
        timer.Stop();
        service.CancelLogin();
        PhoneInput.Clear();
        CodeInput.Clear();
        Consent.IsChecked = false;
        AuthPanel.Visibility = Visibility.Collapsed;
        Dashboard.Visibility = Visibility.Visible;
        Output.Text = message;
    }
}
