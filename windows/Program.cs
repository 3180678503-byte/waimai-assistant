using System.IO;
using System.Windows;

namespace Waimai;

internal static class Program
{
    [STAThread]
    public static int Main(string[] args)
    {
        try
        {
            var directory = Path.Combine(Environment.GetFolderPath(
                Environment.SpecialFolder.LocalApplicationData), "WaimaiAssistant");
            var store = new LocalStore(directory);
            var provider = new Provider(directory);
            var service = new CouponService(provider, store, TimeProvider.System);
            using var handle = store.Acquire();
            provider.CleanInterrupted();
            if (args.Length == 0)
                return new Application().Run(new MainWindow(service, provider.CheckLink));

            // Authentication and removal always require confirmation in the desktop UI.
            var operation = args switch
            {
                ["preflight"] => service.Check(),
                ["status"] => service.Status(),
                ["query"] => service.History(),
                ["claim"] => service.Claim(),
                _ => throw new LocalError("只接受 preflight、status、query 或 claim，授权请在窗口中操作。")
            };
            Console.WriteLine(operation.GetAwaiter().GetResult());
            return 0;
        }
        catch (Exception e)
        {
            if (args.Length == 0) MessageBox.Show(Message(e), "外卖省钱助手", MessageBoxButton.OK, MessageBoxImage.Information);
            else Console.Error.WriteLine(Message(e));
            return 1;
        }
    }

    // Raw provider exceptions can contain sensitive inputs. Only show our own messages.
    internal static string Message(Exception e) => e switch
    {
        LocalError safe => safe.Message,
        System.Security.Cryptography.CryptographicException => "当前 Windows 用户无法打开原授权，请检查登录账户。",
        OperationCanceledException => "操作超时，请先到美团核对结果，勿重复领券。",
        FileNotFoundException => "运行文件缺失，请核对 Python 环境并重新构建。",
        _ => "本机操作未能完成。请运行环境自检，若已申请请到美团核对，勿重复领券。"
    };
}
