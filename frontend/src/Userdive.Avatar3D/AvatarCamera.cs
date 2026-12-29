using Microsoft.Xna.Framework;
using Userdive.App.Controls.Avatar;

namespace Userdive.Avatar3D;

/// <summary>The camera of <see cref="AvatarStage"/> in the words of MonoGame.</summary>
public static class AvatarCamera
{
    public static (Matrix View, Matrix Projection) Build(LoadedAvatarModel model, AvatarVariant variant, bool faceCrop, int width, int height)
    {
        var (view, projection, _) = AvatarStage.Build(model, variant, faceCrop, width, height);
        return (view, projection);
    }

    public static Vector3 Hex(string? hex, Vector3 other)
    {
        var s = hex?.Trim().TrimStart('#');
        return s is { Length: 6 } && int.TryParse(s, System.Globalization.NumberStyles.HexNumber, null, out var n) ? new Vector3(n >> 16, n >> 8 & 255, n & 255) / 255f : other;
    }
}
