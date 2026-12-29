namespace Userdive.Avatar3D;

public sealed record GpuProbeResult(bool Available, string AdapterName, string Reason);

/// <summary>
/// Whether 3D may be drawn here. Before anything is started only what needs no device is asked; the one honest answer comes from the
/// OpenGL device itself, which tells by its name whether a graphics card draws or the processor pretends to be one.
/// USERDIVE_FORCE_LIVE2D=1 says no in any case, so that the way back can be tried on a computer with a card.
/// </summary>
public static class GpuProbe
{
    public const string ForceVariable = "USERDIVE_FORCE_LIVE2D";
    private static readonly string[] Pretenders = ["llvmpipe", "softpipe", "swrast", "software rasterizer", "swiftshader", "gdi generic", "microsoft basic render", "mesa offscreen", "warp"];

    public static GpuProbeResult Check()
    {
        if (Environment.GetEnvironmentVariable(ForceVariable) is "1" or "true" or "TRUE" or "yes")
            return new(false, "", $"已通过环境变量 {ForceVariable} 强制关闭 3D");
        if (OperatingSystem.IsMacOS())
            return new(false, "", "macOS 版还没有在真机上验证 3D");        // windows may be made on the first thread only there, and that one belongs to Avalonia
        return new(true, "", "");
    }

    /// <summary>What the driver calls itself: is that a graphics card?</summary>
    public static GpuProbeResult Judge(string? device)
    {
        var name = device?.Trim() ?? "";
        if (name.Length == 0) return new(false, "", "读不到显卡名称");
        foreach (var p in Pretenders)
            if (name.Contains(p, StringComparison.OrdinalIgnoreCase)) return new(false, name, $"没有显卡加速（{name}）");
        return new(true, name, "");
    }
}
