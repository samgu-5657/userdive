using Microsoft.Xna.Framework;
using Userdive.App.Controls.Avatar;

namespace Userdive.Avatar3D;

/// <summary>Portrait-lens camera framing for full-body, bust, and tight face views.</summary>
public static class AvatarCamera
{
    public static (Matrix View, Matrix Projection) Build(
        LoadedAvatarModel model,
        AvatarVariant variant,
        bool faceCrop,
        int width,
        int height)
    {
        var aspect = MathF.Max(0.25f, width / (float)Math.Max(1, height));
        var size = model.Size;
        var minY = model.BoundsMin.Y;
        var maxY = model.BoundsMax.Y;
        var fullHeight = MathF.Max(0.2f, size.Y);

        Vector3 target;
        float visibleHeight;
        if (faceCrop)
        {
            // Focus on head/face region of the bust model.
            target = new Vector3(model.Center.X, maxY - fullHeight * 0.27f, model.Center.Z);
            visibleHeight = fullHeight * 0.50f;
        }
        else if (variant == AvatarVariant.Bust)
        {
            target = new Vector3(model.Center.X, minY + fullHeight * 0.54f, model.Center.Z);
            visibleHeight = fullHeight * 1.08f;
        }
        else
        {
            target = new Vector3(model.Center.X, minY + fullHeight * 0.50f, model.Center.Z);
            visibleHeight = fullHeight * 1.12f;
        }

        // Cozy portrait FOV (~28°) keeps proportions close to 2D/Live2D illustrations.
        const float fov = 0.488692f;
        var distByHeight = (visibleHeight * 0.5f) / MathF.Tan(fov * 0.5f);
        var visibleWidth = MathF.Max(0.25f, size.X * (faceCrop ? 0.55f : 1.08f));
        var distByWidth = (visibleWidth * 0.5f) / (MathF.Tan(fov * 0.5f) * aspect);
        var distance = MathF.Max(distByHeight, distByWidth) + size.Z * 0.5f;

        var eye = target + new Vector3(0f, visibleHeight * 0.02f, distance);
        var view = Matrix.CreateLookAt(eye, target, Vector3.Up);
        var projection = Matrix.CreatePerspectiveFieldOfView(fov, aspect, 0.05f, MathF.Max(20f, distance * 4f));
        return (view, projection);
    }

    public static Color ParseHex(string? hex, Color fallback)
    {
        if (string.IsNullOrWhiteSpace(hex)) return fallback;
        var s = hex.Trim().TrimStart('#');
        if (s.Length == 6 &&
            byte.TryParse(s[..2], System.Globalization.NumberStyles.HexNumber, null, out var r) &&
            byte.TryParse(s[2..4], System.Globalization.NumberStyles.HexNumber, null, out var g) &&
            byte.TryParse(s[4..6], System.Globalization.NumberStyles.HexNumber, null, out var b))
            return new Color(r, g, b, (byte)255);
        return fallback;
    }
}
