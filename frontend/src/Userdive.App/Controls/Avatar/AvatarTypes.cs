namespace Userdive.App.Controls.Avatar;

/// <summary>Model file variant selected per UI scenario: full-body or upper-body (bust).</summary>
public enum AvatarVariant
{
    /// <summary>Full-body model (full.vrm / full.glb).</summary>
    Full,
    /// <summary>Upper-body model (bust.vrm / bust.glb). Used for both bust and cropped face views.</summary>
    Bust,
}

/// <summary>User-selectable rendering pipeline mode.</summary>
public enum AvatarRenderMode
{
    /// <summary>Use 3D (MonoGame) when GPU acceleration is available, otherwise fall back to Live2D.</summary>
    Auto,
    /// <summary>Prefer 3D (MonoGame); still falls back to Live2D if no GPU renderer is available.</summary>
    Prefer3D,
    /// <summary>Force the existing 2D/Live2D puppet pipeline.</summary>
    Live2D,
}

/// <summary>Effective rendering backend currently active.</summary>
public enum ActiveAvatarBackend
{
    Live2D,
    MonoGame3D,
}

public static class AvatarVariantMap
{
    /// <summary>Maps Figure.Part ("full" | "bust" | "face") to the backing 3D model variant.</summary>
    public static AvatarVariant FromPart(string? part) =>
        string.Equals(part, "full", StringComparison.OrdinalIgnoreCase)
            ? AvatarVariant.Full
            : AvatarVariant.Bust;

    public static bool IsFaceCrop(string? part) =>
        string.Equals(part, "face", StringComparison.OrdinalIgnoreCase);

    /// <summary>Returns the canonical relative model filename (without extension) for a variant.</summary>
    public static string FileStem(this AvatarVariant variant) => variant == AvatarVariant.Full ? "full" : "bust";

    /// <summary>Chinese label for UI and diagnostics.</summary>
    public static string DisplayName(this AvatarVariant variant) => variant == AvatarVariant.Full ? "全身" : "上半身";
}

public static class AvatarModeNames
{
    public static string ToStorage(AvatarRenderMode mode) => mode switch
    {
        AvatarRenderMode.Prefer3D => "3d",
        AvatarRenderMode.Live2D => "live2d",
        _ => "auto",
    };

    public static AvatarRenderMode FromStorage(string? value) => value?.ToLowerInvariant() switch
    {
        "3d" or "monogame" or "vrm" => AvatarRenderMode.Prefer3D,
        "live2d" or "2d" => AvatarRenderMode.Live2D,
        _ => AvatarRenderMode.Auto,
    };

    public static string DisplayName(AvatarRenderMode mode) => mode switch
    {
        AvatarRenderMode.Prefer3D => "3D",
        AvatarRenderMode.Live2D => "Live2D",
        _ => "自动",
    };
}
