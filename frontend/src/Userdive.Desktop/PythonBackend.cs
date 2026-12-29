using System.Diagnostics;
using System.Text;
using System.Text.Json;
using Userdive.App.Backend;

namespace Userdive.Desktop;

/// <summary>The assistant in its own process. It ends when its standard input is closed, so it can never outlive the window.</summary>
public sealed class PythonBackend(Places places, bool tryOut) : IBackend, IDisposable
{
    private readonly Lock _writing = new();
    private readonly Queue<string> _errors = new();
    private Process? _process;
    private volatile bool _leaving, _saidFatal;

    public event Action<JsonElement>? Said;

    public void Start()
    {
        var start = new ProcessStartInfo(places.Python)
        {
            UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = places.Backend,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false), StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
        };
        foreach (var arg in (string[])["-m", "bridge", "--data", places.Data, "--window-process", Environment.ProcessId.ToString()]) start.ArgumentList.Add(arg);
        if (tryOut) start.ArgumentList.Add("--try-out");
        start.Environment["PYTHONPATH"] = Path.Combine(places.Backend, "src");
        start.Environment["PYTHONUTF8"] = "1";
        start.Environment["PYTHONNOUSERSITE"] = "1";
        start.Environment["PYTHONDONTWRITEBYTECODE"] = "1";           // the program's own folder is not written to
        start.Environment.Remove("PYTHONHOME");
        try
        {
            _process = Process.Start(start) ?? throw new InvalidOperationException("no process");
        }
        catch (Exception e)
        {
            Fatal($"后台没有启动成功（{e.GetType().Name}）。找的是 {places.Python}");
            return;
        }
        new Thread(Listen) { IsBackground = true, Name = "backend-out" }.Start();
        new Thread(Complaints) { IsBackground = true, Name = "backend-err" }.Start();
    }

    public void Order(string what, params object[] args)
    {
        lock (_writing)
        {
            if (_process is not { HasExited: false } p) return;
            try
            {
                p.StandardInput.Write(OrderLine.Write(what, args) + "\n");
                p.StandardInput.Flush();
            }
            catch (IOException) { }              // it is ending; Listen tells
        }
    }

    /// <summary>Lets it finish: a running task is stopped, keys are let go, the model is ended.</summary>
    public async Task Stop()
    {
        _leaving = true;
        if (_process is not { HasExited: false } p) return;
        Order("quit");
        using var patience = new CancellationTokenSource(TimeSpan.FromSeconds(15));
        try
        {
            await p.WaitForExitAsync(patience.Token);
        }
        catch (OperationCanceledException)
        {
            p.Kill(entireProcessTree: true);
        }
    }

    public void Dispose() => _process?.Dispose();

    private void Listen()
    {
        var p = _process!;
        while (p.StandardOutput.ReadLine() is { } line)
        {
            JsonElement said;
            try
            {
                using var read = JsonDocument.Parse(line);
                said = read.RootElement.Clone();
            }
            catch (JsonException) { continue; }
            _saidFatal |= said.Text("event") == "fatal";
            Said?.Invoke(said);
        }
        if (_leaving || _saidFatal) return;
        string last;
        lock (_errors) last = string.Join('\n', _errors);
        Fatal("后台自己退出了，正在做的事已经停下。请重新打开桌面助手。" + (last == "" ? "" : "\n\n" + last));
    }

    private void Complaints()
    {
        while (_process!.StandardError.ReadLine() is { } line)
            lock (_errors)
            {
                _errors.Enqueue(line);
                if (_errors.Count > 4) _errors.Dequeue();
            }
    }

    private void Fatal(string text)
    {
        using var buffer = new MemoryStream();
        using (var w = new Utf8JsonWriter(buffer))
        {
            w.WriteStartObject();
            w.WriteString("event", "fatal");
            w.WriteString("text", text);
            w.WriteEndObject();
        }
        using var json = JsonDocument.Parse(buffer.ToArray());
        Said?.Invoke(json.RootElement.Clone());
    }
}
