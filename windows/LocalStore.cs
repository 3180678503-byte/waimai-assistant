using System.IO;
using System.Security.Cryptography;
using System.Text.Json;

namespace Waimai;

internal sealed record Account(JsonElement Auth, string LastAttempt = "",
    string? ReceiptDay = null, JsonElement? Ledger = null, int Version = 1);

// The exclusive handle spans verification, reservation and receipt persistence.
internal sealed class LocalStore(string directory)
{
    private readonly string vault = Path.Combine(directory, "account.bin");
    private readonly string marker = Path.Combine(directory, "last-attempt");

    public FileStream Acquire()
    {
        Directory.CreateDirectory(directory);
        try
        {
            return File.Open(Path.Combine(directory, "instance.lock"),
                FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
        }
        catch (IOException)
        {
            throw new LocalError("无法获取运行锁，请检查是否已经打开外卖省钱助手。");
        }
    }

    public Account? Read()
    {
        byte[] encrypted;
        try { encrypted = File.ReadAllBytes(vault); }
        catch (FileNotFoundException) { return null; }
        var data = ProtectedData.Unprotect(encrypted, null, DataProtectionScope.CurrentUser);
        try
        {
            var record = JsonSerializer.Deserialize<Account>(data);
            if (record is not { Version: 1, Auth.ValueKind: JsonValueKind.Object })
                throw new LocalError("本机记录格式异常，未覆盖原授权。");
            return record;
        }
        finally { CryptographicOperations.ZeroMemory(data); }
    }

    public void Save(Account account)
    {
        var plain = JsonSerializer.SerializeToUtf8Bytes(account);
        try
        {
            var data = ProtectedData.Protect(plain, null, DataProtectionScope.CurrentUser);
            Replace(vault, data);
            if (!File.ReadAllBytes(vault).AsSpan().SequenceEqual(data))
                throw new LocalError("无法确认本机授权写入。");
        }
        finally { CryptographicOperations.ZeroMemory(plain); }
    }

    private static void Replace(string file, byte[] bytes)
    {
        var temp = file + "." + Guid.NewGuid().ToString("N");
        try
        {
            using (var stream = File.Open(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                stream.Write(bytes);
                stream.Flush(flushToDisk: true);
            }
            File.Move(temp, file, overwrite: true);
        }
        finally { File.Delete(temp); }
    }

    public void Forget() => File.Delete(vault);

    public bool Attempted(string day)
    {
        string value;
        try { value = File.ReadAllText(marker); }
        catch (FileNotFoundException) { return false; }
        if (value.Length != 8 || !value.All(char.IsAsciiDigit))
            throw new LocalError("本机领券日期记录异常，已停止申请。");
        return string.CompareOrdinal(value, day) >= 0;
    }

    public void Reserve(string day)
    {
        if (Attempted(day)) throw new LocalError("当日已有申请记录。");
        Replace(marker, System.Text.Encoding.ASCII.GetBytes(day));
    }
}
