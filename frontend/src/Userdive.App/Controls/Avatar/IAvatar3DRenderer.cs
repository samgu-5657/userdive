namespace Userdive.App.Controls.Avatar;

/// <summary>Premultiplied RGBA8888 offscreen frame produced by a 3D avatar renderer.</summary>
public readonly record struct AvatarFrame(int Width, int Height, byte[] RgbaPixels)
{
    public bool IsValid => Width > 0 && Height > 0 && RgbaPixels.Length >= Width * Height * 4;
}

/// <summary>Parameters for rendering one frame of a 3D avatar variant inside an Avalonia control.</summary>
public sealed record AvatarFrameRequest(
    AvatarConfig Config,
    AvatarVariant Variant,
    bool FaceCrop,
    string Look,
    Pose Pose,
    int Width,
    int Height,
    int Loud,
    bool IsNight)
{
    /// <summary>Who asks. Two figures of the same size are still two: each moves by itself and keeps its own pictures.</summary>
    public object? Slot { get; init; }
}

/// <summary>
/// Pluggable 3D rendering backend injected by desktop hosts (MonoGame on .NET 10).
/// Kept free of MonoGame types so Userdive.App remains trimmable and WebAssembly-safe.
/// </summary>
public interface IAvatar3DRenderer : IDisposable
{
    /// <summary>True when hardware GPU acceleration is initialized and ready for 3D rendering.</summary>
    bool IsGpuAvailable { get; }

    /// <summary>Human-readable backend identifier (e.g. "MonoGame DesktopGL / AMD Radeon RX 7900 XT").</summary>
    string BackendName { get; }

    /// <summary>Chinese reason when IsGpuAvailable is false; empty when healthy.</summary>
    string FallbackReason { get; }

    /// <summary>Renders one transparent premultiplied RGBA frame. Returns false to trigger Live2D fallback for that frame.</summary>
    bool TryRender(AvatarFrameRequest request, out AvatarFrame frame);

    /// <summary>The first picture for this figure is on its way: better nothing for a moment than another figure that jumps into this one.</summary>
    bool IsComing(AvatarFrameRequest request) => false;

    /// <summary>There is a newer picture, or 3D has just turned out to be impossible. Comes from any thread.</summary>
    event Action? FrameReady { add { } remove { } }
}
