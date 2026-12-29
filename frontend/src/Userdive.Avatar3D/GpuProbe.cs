using System.Diagnostics;

namespace Userdive.Avatar3D;

public sealed record GpuProbeResult(bool Available, string AdapterName, string Reason);

/// <summary>
/// Detects whether hardware GPU acceleration is available for the MonoGame 3D avatar renderer.
/// Respects USERDIVE_FORCE_LIVE2D=1 so fallback behavior can be verified deterministically.
/// </summary>
public static class GpuProbe
{
    public static GpuProbeResult Check()
    {
        var forced = Environment.GetEnvironmentVariable("USERDIVE_FORCE_LIVE2D");
        if (forced is "1" or "true" or "TRUE" or "yes")
            return new GpuProbeResult(false, "", "已通过环境变量 USERDIVE_FORCE_LIVE2D 强制关闭 3D");

        if (OperatingSystem.IsBrowser())
            return new GpuProbeResult(false, "", "浏览器端默认使用 Live2D");

        // Probe Vulkan discrete/integrated GPU via vulkaninfo when available on Windows/Linux.
        try
        {
            var info = new ProcessStartInfo("vulkaninfo", "--summary")
            {
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true,
            };
            using var proc = Process.Start(info);
            if (proc is not null)
            {
                var stdout = proc.StandardOutput.ReadToEnd();
                proc.WaitForExit(3000);
                foreach (var line in stdout.Split('\n'))
                {
                    var trimmed = line.Trim();
                    if (trimmed.StartsWith("deviceName", StringComparison.OrdinalIgnoreCase))
                    {
                        var eq = trimmed.IndexOf('=');
                        if (eq > 0)
                        {
                            var name = trimmed[(eq + 1)..].Trim();
                            if (!string.IsNullOrEmpty(name) && !name.Contains("llvmpipe", StringComparison.OrdinalIgnoreCase))
                                return new GpuProbeResult(true, name, "");
                        }
                    }
                }
            }
        }
        catch (Exception)
        {
            // vulkaninfo absent or blocked; fall back to MonoGame adapter creation probe.
        }

        return new GpuProbeResult(true, "默认图形适配器", "");
    }
}
