using System.Diagnostics;
using System.Windows;

namespace Waimai;

public partial class MiniWindow : Window
{
    private Entry? entry;

    internal MiniWindow(Func<string, Task<Entry>> checkLink)
    {
        InitializeComponent();
        LinkInput.TextChanged += (_, _) =>
        {
            entry = null;
            OpenButton.Visibility = CopyButton.Visibility = Visibility.Collapsed;
            LinkResult.Text = "请先检查当前内容。不要粘贴登录凭证或验证码。";
        };
        InspectButton.Click += async (_, _) =>
        {
            InspectButton.IsEnabled = false;
            LinkInput.IsReadOnly = true;
            ClearButton.IsEnabled = false;
            try
            {
                entry = await checkLink(LinkInput.Text);
                LinkResult.Text = entry.Message;
                if (entry.Url != null)
                {
                    CopyButton.Content = "复制美团网址";
                    OpenButton.Visibility = CopyButton.Visibility = Visibility.Visible;
                }
                else if (entry.ShortCode != null)
                {
                    CopyButton.Content = "复制微信分享码";
                    CopyButton.Visibility = Visibility.Visible;
                }
            }
            catch
            {
                LinkResult.Text = "本机检查未能完成，请检查 Python 环境和输入内容。";
            }
            finally
            {
                InspectButton.IsEnabled = ClearButton.IsEnabled = true;
                LinkInput.IsReadOnly = false;
            }
        };
        CopyButton.Click += (_, _) =>
        {
            if (entry is null || (entry.Url ?? entry.ShortCode) is not string value) return;
            try
            {
                Clipboard.SetText(value);
                LinkResult.Text = "已复制。" + entry.Message;
            }
            catch { LinkResult.Text = "剪贴板暂不可用。"; }
        };
        OpenButton.Click += (_, _) =>
        {
            if (entry?.Url is not string url) return;
            try
            {
                var uri = CouponService.ValidateLink(url);
                if (uri.IdnHost == "dpurl.cn") throw new LocalError("链接未通过检查。");
                if (MessageBox.Show(this, $"将在浏览器访问 {uri.IdnHost}。仅在信任分享来源时继续，注意核对后续跳转。",
                    "打开候选活动页？", MessageBoxButton.OKCancel, MessageBoxImage.Question,
                    MessageBoxResult.Cancel) == MessageBoxResult.OK)
                    Process.Start(new ProcessStartInfo(uri.AbsoluteUri) { UseShellExecute = true });
            }
            catch { LinkResult.Text = "无法安全打开此链接，请返回微信原卡片核实。"; }
        };
        ClearButton.Click += (_, _) => { LinkInput.Clear(); LinkInput.Focus(); };
        CloseButton.Click += (_, _) => Close();
        Closing += (_, e) => e.Cancel = LinkInput.IsReadOnly;
        Closed += (_, _) => LinkInput.Clear();
    }
}
