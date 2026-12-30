using System.Diagnostics;
using Microsoft.Xna.Framework.Graphics;
using Userdive.App.Controls.Avatar;

namespace Userdive.Avatar3D;

/// <summary>
/// Draws the avatar with MonoGame into a picture that Avalonia then shows. Nobody waits for it: whoever asks gets the newest picture there
/// is, and is told by FrameReady when there is a better one. Every figure on the screen has its own motion and its own pictures.
/// </summary>
public sealed class MonoGameAvatarRenderer : IAvatar3DRenderer
{
    private sealed class Figure
    {
        public AvatarFrameRequest Wanted = null!;
        public bool Queued;
        public AvatarFrame Frame;
        public string Drawn = "", FirstAsked = "";
        public long AskedAt = Stopwatch.GetTimestamp();
        public readonly byte[][] Pixels = new byte[4][];
        public int Next;
        public AvatarMotion? Motion;
        public int Failures;
    }

    private readonly string _assetRoot;
    private readonly Lock _gate = new();
    private readonly Dictionary<object, Figure> _figures = [];
    private readonly Dictionary<string, AvatarScene?> _scenes = new(StringComparer.OrdinalIgnoreCase);
    private AvatarPainter? _painter;
    private volatile bool _disposed, _available;
    private volatile string _name = "MonoGame DesktopGL", _reason;
    private int _failures;

    /// <param name="assetRoot">Where assets/avatar lies: beside the program, not among the data of the user.</param>
    public MonoGameAvatarRenderer(string? assetRoot = null)
    {
        _assetRoot = assetRoot ?? AppContext.BaseDirectory;
        var may = GpuProbe.Check();
        (_available, _reason) = (may.Available, may.Reason);
        if (!may.Available) return;
        DrawingThread.Do(device =>
        {
            if (device is null) { GiveUp(DrawingThread.Trouble); return; }
            var found = GpuProbe.Judge(device.Adapter?.Description);
            _name = $"MonoGame DesktopGL / {found.AdapterName}";
            if (!found.Available) { GiveUp(found.Reason); return; }
            try { _painter = new AvatarPainter(device); }
            catch (Exception e) { GiveUp($"着色器无法载入：{e.Message}"); return; }
            IsReady = true;
            FrameReady?.Invoke();
        });
    }

    public event Action? FrameReady;
    /// <summary>The device is there. Before that IsGpuAvailable is a hope.</summary>
    public bool IsReady { get; private set; }
    public bool IsGpuAvailable => _available && !_disposed;
    public string BackendName => _name;
    public string FallbackReason => _reason;
    /// <summary>For pictures and tests: wait for the picture that was asked for.</summary>
    public bool Waits { get; set; }
    /// <summary>How long the last picture took on the drawing thread.</summary>
    public double LastMilliseconds { get; private set; }
    /// <summary>How many pictures were drawn so far.</summary>
    public int Drawn { get; private set; }

    public bool TryRender(AvatarFrameRequest request, out AvatarFrame frame)
    {
        frame = default;
        if (!IsGpuAvailable || request.Width <= 0 || request.Height <= 0) return false;
        var key = Key(request);
        Figure f;
        bool ask;
        lock (_gate)
        {
            var slot = request.Slot ?? $"{request.Variant}|{request.FaceCrop}|{request.Width}x{request.Height}|{request.Config.OutfitId}";
            if (!_figures.TryGetValue(slot, out f!)) _figures[slot] = f = new Figure();
            (f.Wanted, f.AskedAt) = (request, Stopwatch.GetTimestamp());
            ask = !f.Queued && f.Drawn != key;
            if (ask) f.Queued = true;
            if (_figures.Count > 24) Forget();
        }
        if (ask)
        {
            using var done = Waits ? new ManualResetEventSlim() : null;
            DrawingThread.Do(_ => { try { Draw(f); } finally { done?.Set(); } });
            done?.Wait(TimeSpan.FromSeconds(20));
        }
        lock (_gate) frame = f.Frame;
        return frame.IsValid;
    }

    /// <summary>The first picture is on its way. Until it is there nothing is shown rather than another figure for a moment.</summary>
    public bool IsComing(AvatarFrameRequest request)
    {
        lock (_gate) return IsGpuAvailable && request.Slot is { } s && _figures.TryGetValue(s, out var f) && !f.Frame.IsValid && f.Failures == 0;
    }

    public string ResolveModelPath(AvatarConfig config, AvatarVariant variant)
    {
        var own = config.ModelPathFor(variant);
        var candidates = new List<string>();
        if (!string.IsNullOrWhiteSpace(own))
        {
            var path = Path.IsPathRooted(own) ? own : Path.Combine(_assetRoot, own);
            candidates.AddRange([path, Path.ChangeExtension(path, ".glb")]);
        }
        foreach (var kind in (string[])[".vrm", ".glb"]) candidates.Add(Path.Combine(_assetRoot, "assets", "avatar", variant.FileStem() + kind));
        return candidates.Find(File.Exists) ?? candidates[0];
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;
        if (_painter is null && _scenes.Count == 0) return;
        DrawingThread.Do(_ =>
        {
            foreach (var s in _scenes.Values) s?.Dispose();
            _scenes.Clear();
            _painter?.Dispose();
            _painter = null;
        });
    }

    private void Draw(Figure f)
    {
        AvatarFrameRequest r;
        lock (_gate) (r, f.Queued) = (f.Wanted, false);
        if (_disposed || _painter is not { } painter || !_available) return;
        var began = Stopwatch.GetTimestamp();
        try
        {
            var path = ResolveModelPath(r.Config, r.Variant);
            if (!_scenes.TryGetValue(path, out var scene))
                _scenes[path] = scene = VrmModelLoader.TryLoad(path) is { } model ? new AvatarScene(painter.Device, model) : null;
            if (scene is null) throw new FileNotFoundException("找不到或读不懂形象模型", path);
            if (f.Motion?.Model != scene.Model) f.Motion = new AvatarMotion(scene.Model);
            f.Motion.Go(r.Pose, r.Look);
            var pixels = f.Pixels[f.Next] is { } p && p.Length == r.Width * r.Height * 4 ? p : f.Pixels[f.Next] = new byte[r.Width * r.Height * 4];
            f.Next = (f.Next + 1) % f.Pixels.Length;              // the newest ones may still be on their way to the screen
            painter.Paint(scene, f.Motion, r, pixels);
            lock (_gate) (f.Frame, f.Drawn, f.Failures) = (new AvatarFrame(r.Width, r.Height, pixels), Key(r), 0);
            _failures = 0;
            Drawn++;
        }
        catch (Exception e)
        {
            lock (_gate) (f.Failures, f.Frame) = (f.Failures + 1, default);
            if (++_failures >= 5 || e is FileNotFoundException) GiveUp(e is FileNotFoundException x ? $"{x.Message}（{Path.GetFileName(x.FileName)}）" : $"3D 渲染出错：{e.Message}");
        }
        LastMilliseconds = Stopwatch.GetElapsedTime(began).TotalMilliseconds;
        FrameReady?.Invoke();
    }

    private void GiveUp(string reason)
    {
        (_reason, _available) = (reason, false);
        FrameReady?.Invoke();
    }

    private void Forget()
    {
        foreach (var old in _figures.Where(f => Stopwatch.GetElapsedTime(f.Value.AskedAt).TotalSeconds > 20 && !f.Value.Queued).Select(f => f.Key).ToArray()) _figures.Remove(old);
    }

    private static string Key(AvatarFrameRequest r) =>
        $"{r.Width}x{r.Height}|{r.Variant}|{r.FaceCrop}|{r.Look}|{r.IsNight}|{r.Pose}|{r.Config.OutfitId}|{r.Config.HairColorHex}|{r.Config.AccentColorHex}|{r.Config.SkinColorHex}|{r.Config.EyeColorHex}|{r.Config.FullModelPath}|{r.Config.BustModelPath}|{string.Join(',', r.Config.Parts.Select(p => p.Key + "=" + p.Value))}";
}
