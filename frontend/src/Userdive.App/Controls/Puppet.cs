using Avalonia;
using Avalonia.Media;
using Avalonia.Platform;
using Avalonia.Rendering.SceneGraph;
using Avalonia.Skia;
using SkiaSharp;

namespace Userdive.App.Controls;

/// <summary>How she holds herself in one moment. Everything is 0 when she stands still.</summary>
/// <param name="Time">Seconds, for whatever swings by itself.</param>
/// <param name="Life">How much swings by itself: 0 nothing, 1 as usual, more when she is busy.</param>
/// <param name="Look">Where eyes and head turn, -1 to 1.</param>
/// <param name="Lag">How far hair and cloth are behind the movement of the body.</param>
/// <param name="Tilt">The head to the side, in radians.</param>
/// <param name="Hop">Height above the ground, as a part of her size; below 0 she bends her knees.</param>
/// <param name="Blink">0 open, 1 closed.</param>
/// <param name="Talk">How far the mouth is stretched, 0 to 1.</param>
public readonly record struct Pose(float Time, float Life, SKPoint Look, SKPoint Lag, float Tilt, float Hop, float Blink, float Talk);

/// <summary>
/// Moves a flat picture the way a puppet moves: the picture lies on a net of points, and the points are pushed about, the
/// eyes most of all, then the upper body, the hair and the cloth. The net is fine at the face and wide elsewhere.
/// </summary>
internal sealed class Puppet(Rect place, Rect cut, Outfit worn, string before, string look, float part, Pose pose, bool fades) : ICustomDrawOperation
{
    private static readonly SKSamplingOptions Smooth = new(SKFilterMode.Linear, SKMipmapMode.Linear);

    public Rect Bounds => place.Inflate(new Thickness(place.Width * 0.12, place.Height * 0.12));
    public bool HitTest(Point p) => place.Contains(p);
    public bool Equals(ICustomDrawOperation? other) => false;
    public void Dispose() { }

    public void Render(ImmediateDrawingContext context)
    {
        if (context.TryGetFeature<ISkiaSharpApiLeaseFeature>() is not { } feature) return;
        using var lease = feature.Lease();
        var canvas = lease.SkCanvas;
        var seen = cut.Intersect(new Rect(Outfit.Whole));
        Draw(canvas, "figure", seen, 1);
        // The faces lie on the same net. To go back to "off", which is the picture itself, the old face fades instead.
        bool had = Has(before), has = Has(look);
        if (part < 1 && had) Draw(canvas, before, worn.FaceRect, has ? 1 : 1 - part);
        if (has) Draw(canvas, look, worn.FaceRect, part);
        if (pose.Blink > 0) Draw(canvas, "blink", worn.FaceRect, pose.Blink);
    }

    private static bool Has(string mood) => Array.IndexOf(Wardrobe.Moods, mood) >= 0;

    private void Draw(SKCanvas canvas, string name, Rect area, float opacity)
    {
        var picture = Wardrobe.Picture(worn, name);
        var (xs, ys) = (Lines(area.X, area.Right, worn.FaceAt.X), Lines(area.Y, area.Bottom, worn.FaceAt.Y));
        int w = xs.Count, h = ys.Count;
        var (points, texture, colors) = (new SKPoint[w * h], new SKPoint[w * h], new SKColor[w * h]);
        var (dx, dy) = name == "figure" ? (0f, 0f) : ((float)area.X, (float)area.Y);
        double scale = place.Width / cut.Width, foot = place.Bottom;
        for (var j = 0; j < h; j++)
        for (var i = 0; i < w; i++)
        {
            var at = new SKPoint(xs[i], ys[j]);
            var to = Bend(at, name == "figure" ? "off" : name);
            double x = place.X + (to.X - cut.X) * scale, y = place.Y + (to.Y - cut.Y) * scale;
            // a hop: up in the air, and wider while she lands
            if (pose.Hop > 0) y -= pose.Hop * place.Height;
            else if (pose.Hop < 0) (x, y) = (place.Center.X + (x - place.Center.X) * (1 - pose.Hop * 0.5), foot - (foot - y) * (1 + pose.Hop));
            var n = j * w + i;
            points[n] = new SKPoint((float)x, (float)y);
            texture[n] = new SKPoint(at.X - dx, at.Y - dy);
            var down = (at.Y - cut.Y) / cut.Height;
            var strength = opacity * (fades ? Math.Clamp((1 - down) / 0.26, 0, 1) : 1);
            colors[n] = SKColors.White.WithAlpha((byte)Math.Round(255 * strength));
        }
        var corners = new ushort[(w - 1) * (h - 1) * 6];
        var k = 0;
        for (var j = 0; j < h - 1; j++)
        for (var i = 0; i < w - 1; i++)
        {
            ushort a = (ushort)(j * w + i), b = (ushort)(a + 1), c = (ushort)(a + w), d = (ushort)(c + 1);
            foreach (var corner in (ReadOnlySpan<ushort>)[a, b, c, b, d, c]) corners[k++] = corner;
        }
        using var net = SKVertices.CreateCopy(SKVertexMode.Triangles, points, texture, colors, corners);
        using var shader = picture.ToShader(SKShaderTileMode.Clamp, SKShaderTileMode.Clamp, Smooth);
        using var paint = new SKPaint { Shader = shader, IsAntialias = true };
        canvas.DrawVertices(net, SKBlendMode.Modulate, paint);
    }

    /// <summary>The lines of the net: every 7 pixels near the face, every 34 elsewhere.</summary>
    private static List<float> Lines(double from, double to, double face)
    {
        var lines = new List<float> { (float)from };
        while (lines[^1] < to - 0.01)
        {
            var near = Math.Abs(lines[^1] - face) < 96;
            var next = lines[^1] + (near ? 7f : 34f);
            if (!near && lines[^1] < face && next > face - 92) next = (float)Math.Max(lines[^1] + 1, face - 92);
            lines.Add((float)Math.Min(next, to));
        }
        return lines;
    }

    private static float Soft(float distance, float inner, float outer)
    {
        var t = Math.Clamp((outer - distance) / (outer - inner), 0, 1);
        return t * t * (3 - 2 * t);
    }

    /// <summary>Where a point of the picture goes. face: whose eyes lie there. All numbers are pixels of the picture.</summary>
    internal SKPoint Bend(SKPoint p, string face = "off")
    {
        var (f, t, life) = (worn.FaceAt, pose.Time, pose.Life);
        float fx = (float)f.X, fy = (float)f.Y, x = p.X, y = p.Y;
        float ox = p.X - fx, oy = p.Y - fy;

        // eyes: each iris slides as a whole and keeps its size, so that both stay equally big
        if (worn.Eyes.TryGetValue(face, out var eyes))
        {
            foreach (var eye in (ReadOnlySpan<Point>)[eyes.Left, eyes.Right])
            {
                float ex = p.X - (float)eye.X, ey = p.Y - (float)eye.Y, near = Soft(MathF.Sqrt(ex * ex + ey * ey * 0.7f), 11, 22);
                x += pose.Look.X * 2.6f * near;
                y += pose.Look.Y * 1.5f * near;
            }
        }
        if (pose.Talk > 0)
        {
            float mx = p.X - (float)worn.Mouth.X, my = p.Y - (float)worn.Mouth.Y;
            y += (my + 5) * pose.Talk * 0.4f * Soft(MathF.Sqrt(mx * mx * 0.6f + my * my), 5, 22);
        }

        // She leans from the waist: head, neck and shoulders go together, and nothing is pulled off the body.
        var up = Math.Clamp((430 - oy) / 480, 0, 1);
        var lean = up * up * (3 - 2 * up);
        x += pose.Look.X * 6.5f * lean;
        y += pose.Look.Y * 2.5f * lean;
        var tilt = (pose.Tilt * 0.6f + pose.Look.X * 0.012f + MathF.Sin(t * 0.9f) * 0.008f * life) * lean;
        float nx = x - fx, ny = y - (fy + 210);
        x += -ny * tilt;
        y += nx * tilt;
        // the face a very little more than the hair around it: enough for the eye to see a turn
        var front = Soft(MathF.Sqrt(ox * ox * 0.9f + oy * oy), 30, 110);
        x += pose.Look.X * 2.4f * front;
        y += pose.Look.Y * 1.8f * front;

        // breath: the chest rises, the shoulders with it
        var breath = MathF.Sin(t * 1.7f) * life;
        var chest = Soft(MathF.Sqrt(ox * ox * 0.6f + (oy - 185) * (oy - 185)), 40, 210);
        y -= breath * 2.6f * chest;
        x += ox * breath * 0.007f * chest;

        // hair and cloth: the further out and down, the freer
        var free = Math.Clamp((MathF.Abs(ox) - 85) / 230, 0, 1) * Math.Clamp((oy + 40) / 260, 0, 1);
        var side = ox < 0 ? 0f : 1.4f;
        x += (MathF.Sin(t * 1.35f - p.Y * 0.0105f + side) * 9f * life + pose.Lag.X * 24) * free;
        y += (MathF.Cos(t * 1.1f - p.Y * 0.008f + side) * 4f * life + pose.Lag.Y * 12) * free;
        var skirt = Math.Clamp((oy - 330) / 420, 0, 1) * (1 - 0.8f * Soft(MathF.Abs(ox), 30, 110) * Math.Clamp((oy - 800) / 60, 0, 1));
        x += (MathF.Sin(t * 1.05f + p.X * 0.006f - p.Y * 0.004f) * 8f * life + pose.Lag.X * 18) * skirt;
        y += MathF.Sin(t * 1.3f + p.X * 0.012f) * 2.4f * life * skirt;

        // the one lock that never lies down
        var lock_ = Math.Clamp((-oy - 112) / 70, 0, 1) * Soft(MathF.Abs(ox), 40, 170);
        x += (MathF.Sin(t * 2.3f) * 3.5f * life + pose.Lag.X * 18) * lock_;
        y += pose.Lag.Y * 8 * lock_;
        return new SKPoint(x, y);
    }
}

/// <summary>Her bust in one small flat picture, for where many of them stand side by side and none moves.</summary>
internal sealed class Thumbnail(Rect place, Outfit worn) : ICustomDrawOperation
{
    public Rect Bounds => place;
    public bool HitTest(Point p) => place.Contains(p);
    public bool Equals(ICustomDrawOperation? other) => other is Thumbnail t && t.Bounds == Bounds && t.Worn == worn;
    public void Dispose() { }
    private Outfit Worn => worn;

    public void Render(ImmediateDrawingContext context)
    {
        if (context.TryGetFeature<ISkiaSharpApiLeaseFeature>() is not { } feature) return;
        using var lease = feature.Lease();
        var picture = Wardrobe.Picture(worn, "small");
        lease.SkCanvas.DrawImage(picture, SKRect.Create(picture.Width, picture.Height), place.ToSKRect(), new SKSamplingOptions(SKFilterMode.Linear, SKMipmapMode.Linear));
    }
}
