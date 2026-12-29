using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text.Json;

namespace Waimai;

internal sealed record Reply(string State, string? Stage = null, int? Code = null,
    JsonElement? Auth = null, string? Url = null, JsonElement? Ledger = null,
    int? Total = null, string[]? Rows = null, Dictionary<string, string>? Comparison = null,
    bool? FoodMatch = null);

internal interface IProvider
{
    Task<Reply> Send(object request);
}

internal sealed record Entry(string Message, string? ShortCode = null, string? Url = null);

internal sealed class Provider(string directory) : IProvider
{
    private sealed record Runtime(string Python, string PythonDigest, string ArchiveDigest);
    private static readonly JsonSerializerOptions Options = new() { PropertyNameCaseInsensitive = true };
    private const string Bootstrap = """
        import os,sys,runpy
        sys.path.insert(0,os.getcwd())
        runpy.run_path('bridge.py',run_name='__main__')
        """;
    private const string Inspect = """
        import os,sys,json
        sys.path.insert(0,os.getcwd())
        from meituan_link import inspect_entry
        print(json.dumps(inspect_entry(json.load(sys.stdin))))
        """;

    private static Stream Resource(string name) =>
        typeof(Provider).Assembly.GetManifestResourceStream(name)
            ?? throw new LocalError("缺少内置工具，请重新构建。");

    private static void Verify(Stream file, string expected)
    {
        if (!Convert.ToHexString(SHA256.HashData(file)).Equals(expected, StringComparison.OrdinalIgnoreCase))
            throw new LocalError("Python 或内置工具已变化，请核对来源并重新构建。");
    }

    // Remove only this app's interrupted jobs after acquiring the exclusive lock.
    public void CleanInterrupted()
    {
        foreach (var path in Directory.EnumerateDirectories(directory, "job-*"))
        {
            if (Guid.TryParseExact(Path.GetFileName(path)[4..], "N", out _)
                && !File.GetAttributes(path).HasFlag(FileAttributes.ReparsePoint)
                && File.Exists(Path.Combine(path, ".waimai-job")))
                Directory.Delete(path, recursive: true);
        }
    }

    public Task<Reply> Send(object request) => Execute<Reply>(request, false);

    public Task<Entry> CheckLink(string text) => Execute<Entry>(text, true);

    private async Task<T> Execute<T>(object request, bool linkOnly) where T : class
    {
        using var manifest = Resource("runtime.json");
        var runtime = JsonSerializer.Deserialize<Runtime>(manifest)!;
        using var python = File.OpenRead(runtime.Python);
        Verify(python, runtime.PythonDigest);
        var job = Path.Combine(directory, "job-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(job);
        try
        {
            File.WriteAllText(Path.Combine(job, ".waimai-job"), "");
            if (linkOnly)
            {
                using var source = Resource("meituan_link.py");
                using var file = File.Create(Path.Combine(job, "meituan_link.py"));
                source.CopyTo(file);
            }
            else
            {
                using var zip = Resource("tools.zip");
                Verify(zip, runtime.ArchiveDigest);
                zip.Position = 0;
                ZipFile.ExtractToDirectory(zip, job);
            }
            return await Run<T>(runtime.Python, job, request, linkOnly ? Inspect : Bootstrap);
        }
        finally
        {
            try { Directory.Delete(job, recursive: true); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            {
                throw new LocalError("临时目录清理失败。请关闭后重新打开助手并自检，勿重复领券。");
            }
        }
    }

    private static async Task<T> Run<T>(string python, string job, object request, string bootstrap) where T : class
    {
        var start = new ProcessStartInfo(python)
        {
            WorkingDirectory = job, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            ArgumentList = { "-ISB", "-X", "utf8", "-c", bootstrap }
        };
        var env = start.Environment;
        env.Clear();
        env["SystemRoot"] = Environment.GetFolderPath(Environment.SpecialFolder.Windows);
        env["PATH"] = Environment.SystemDirectory;
        env["HOME"] = env["USERPROFILE"] = env["TMP"] = env["TEMP"] = job;
        env["SKILL_CACHE_WORKSPACE"] = Path.Combine(job, "cache");
        env["SKILL_CACHE_PYTHON"] = python;
        using var process = Process.Start(start) ?? throw new LocalError("无法启动本机 Python。");
        using var limit = new CancellationTokenSource(TimeSpan.FromSeconds(120));
        try
        {
            var discard = process.StandardError.BaseStream.CopyToAsync(Stream.Null, limit.Token);
            var result = JsonSerializer.DeserializeAsync<T>(
                process.StandardOutput.BaseStream, Options, limit.Token).AsTask();
            // Never place phone, OTP, or any provider credentials on a command line.
            await JsonSerializer.SerializeAsync(process.StandardInput.BaseStream, request,
                cancellationToken: limit.Token);
            process.StandardInput.Close();
            await Task.WhenAll(process.WaitForExitAsync(limit.Token), discard, result);
            if (process.ExitCode != 0 || await result is not T reply)
                throw new LocalError("本机工具未正常返回，请勿重复领券。");
            return reply;
        }
        finally
        {
            if (!process.HasExited)
            {
                process.Kill(entireProcessTree: true);
                await process.WaitForExitAsync();
            }
        }
    }
}
