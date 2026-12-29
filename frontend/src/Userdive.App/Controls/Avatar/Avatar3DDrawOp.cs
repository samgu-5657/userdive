using Avalonia;
using Avalonia.Media;
using Avalonia.Platform;
using Avalonia.Rendering.SceneGraph;
using Avalonia.Skia;
using SkiaSharp;

namespace Userdive.App.Controls.Avatar;

/// <summary>
/// Draws one premultiplied RGBA frame rendered offscreen by the 3D (MonoGame) backend
/// directly inside Avalonia's visual tree so clips, bubbles, glass, and hit-testing keep working.
/// </summary>
internal sealed class Avatar3DDrawOp(Rect place, AvatarFrame frame, bool fades) : ICustomDrawOperation
{
    private static readonly SKSamplingOptions Smooth = new(SKFilterMode.Linear, SKMipmapMode.Linear);

    public Rect Bounds => place;
    public bool HitTest(Point p) => place.Contains(p);
    public bool Equals(ICustomDrawOperation? other) => false;
    public void Dispose() { }

    public void Render(ImmediateDrawingContext context)
    {
        if (!frame.IsValid || context.TryGetFeature<ISkiaSharpApiLeaseFeature>() is not { } feature) return;
        using var lease = feature.Lease();
        var canvas = lease.SkCanvas;
        var info = new SKImageInfo(frame.Width, frame.Height, SKColorType.Rgba8888, SKAlphaType.Premul);
        using var data = SKData.CreateCopy(frame.RgbaPixels);
        using var image = SKImage.FromPixels(info, data, frame.Width * 4);
        if (image is null) return;
        var dest = new SKRect((float)place.X, (float)place.Y, (float)place.Right, (float)place.Bottom);
        using var paint = new SKPaint { IsAntialias = true };
        if (fades)
        {
            using var maskPaint = new SKPaint
            {
                IsAntialias = true,
                BlendMode = SKBlendMode.DstIn,
                Shader = SKShader.CreateLinearGradient(
                    new SKPoint(dest.Left, dest.Bottom - dest.Height * 0.26f),
                    new SKPoint(dest.Left, dest.Bottom),
                    [SKColors.White, SKColors.Transparent],
                    SKShaderTileMode.Clamp),
            };
            canvas.SaveLayer(dest, null);
            canvas.DrawImage(image, dest, Smooth, paint);
            canvas.DrawRect(dest, maskPaint);
            canvas.Restore();
            return;
        }
        canvas.DrawImage(image, dest, Smooth, paint);
    }
}
