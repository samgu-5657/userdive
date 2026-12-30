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
/// <param name="Look">Where the head turns, -1 to 1; the eyes too, unless <see cref="Gaze"/> says otherwise.</param>
/// <param name="Lag">How far hair and cloth are behind the movement of the body.</param>
/// <param name="Tilt">The head to the side, in radians.</param>
/// <param name="Hop">Height above the ground, as a part of her size; below 0 she bends her knees.</param>
/// <param name="Blink">0 open, 1 closed.</param>
/// <param name="Talk">How far the mouth is stretched, 0 to 1.</param>
public readonly record struct Pose(float Time, float Life, SKPoint Look, SKPoint Lag, float Tilt, float Hop, float Blink, float Talk)
{
    /// <summary>Where the eyes look, when they go further than the head does.</summary>
    public SKPoint? Gaze { get; init; }
    /// <summary>Where the body has turned to; it comes after the head.</summary>
    public SKPoint Body { get; init; }
    /// <summary>The raised forearm at the elbow, and the hand at the wrist, in radians.</summary>
    public float Arm { get; init; }
    public float Hand { get; init; }
    /// <summary>The upper arm lifted for a wave, 0 to 1.</summary>
    public float Raise { get; init; }
    /// <summary>The whole of her leaning over the hips, in radians.</summary>
    public float Lean { get; init; }
    /// <summary>One eye shut: -1 the left one of the picture, 1 the right one.</summary>
    public float Wink { get; init; }
    /// <summary>How much she laughs with her mouth open, while her eyes stay as they are.</summary>
    public float Laugh { get; init; }
}

/// <summary>
/// Moves a flat picture the way a puppet moves: the picture lies on a net of points, and the points are pushed about, the
/// eyes most of all, then the upper body, the hair and the cloth. The net is fine at the face and wide elsewhere.
/// </summary>
internal sealed class Puppet(Rect place, Rect cut, Outfit worn, string before, string look, float part, Pose asked, bool fades) : ICustomDrawOperation
{
    private readonly Pose pose = Rig.All.GetValueOrDefault(worn.Id)?.Bones.Hold(asked) ?? asked;
    private readonly Relief _relief = Wardrobe.Depth(worn);
    private readonly Rig? _rig = Rig.All.GetValueOrDefault(worn.Id);      // null: a picture in one piece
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
        if (_rig is not null)
        {
            // Layers that lie over each other fade together, or the one behind would shine through.
            if (fades) canvas.SaveLayer();
            var faced = false;
            foreach (var (layer, box) in _rig.Layers)
            {
                var kind = _rig.KindOf(layer);
                if (kind is "eye" or "iris") continue;                                                // they come last of all that is on the face
                if (!faced && kind == "front")
                {
                    faced = true;
                    MoodAndEyes(canvas, _rig);                                                        // the other moods lie on the face and under the fringe
                }
                var area = new Rect(box.Left, box.Top, box.Width, box.Height);
                var seen_ = layer switch
                {
                    "laugh" => pose.Laugh, "mouth" => 1 - pose.Laugh,
                    "ear_l" => 1 - Math.Clamp(-pose.Look.X * 2.2f - 0.15f, 0, 1),                    // the far ear goes behind her cheek
                    _ => 1,
                };
                if (seen_ <= 0.01f) continue;
                Draw(canvas, "parts/" + layer, area, seen_, layer);
                // the same layer as it was painted for her turned head: the further she turns, the more of it
                var turned = Math.Clamp((MathF.Abs(pose.Look.X) - 0.15f) / 0.6f, 0, 1);
                if (turned > 0.01f) Draw(canvas, "parts/" + layer, area, seen_ * turned * turned * (3 - 2 * turned), layer, SKBlendMode.SrcOver, pose.Look.X < 0 ? "turned_l" : "turned_r");
            }
            if (fades)
            {
                using var mist = SKShader.CreateLinearGradient(new(0, (float)(place.Bottom - place.Height * 0.26)), new(0, (float)place.Bottom), [SKColors.Black, SKColors.Transparent], SKShaderTileMode.Clamp);
                using var paint = new SKPaint { Shader = mist, BlendMode = SKBlendMode.DstIn };
                canvas.DrawPaint(paint);
                canvas.Restore();
            }
            return;
        }
        Draw(canvas, "figure", seen, 1);
        Faces(canvas);
    }

    private static bool IsOpen(string mood) => mood is "off" or "listening" or "thinking" or "acting" or "ask" or "halted";

    /// <summary>
    /// She has one pair of eyes for every mood in which they are open, so they never change their size or their colour with her mood. Where the picture of
    /// a mood has eyes of its own, skin is laid over them first. A mood with shut eyes keeps what is drawn.
    /// </summary>
    private void MoodAndEyes(SKCanvas canvas, Rig rig)
    {
        if (!IsOpen(before) && part < 1 || !IsOpen(look)) Eyes(canvas, rig, 1);                   // they are under the face that comes or goes
        Mood(canvas);
        if (!IsOpen(look)) return;
        var seen = IsOpen(before) ? 1 : part;
        if (look != "off" || before != "off" && part < 1)
        {
            using var round = new SKPath();
            foreach (var eye in (ReadOnlySpan<SKPoint>)[rig.LeftEye.At, rig.RightEye.At])
                for (var k = 0; k <= 32; k++)
                {
                    var (sin, cos) = MathF.SinCos(k * MathF.Tau / 32);
                    var at = OnScreen(rig.Move("lash_l", new(eye.X + 23 * cos, eye.Y - 1 + 20 * sin), pose));
                    if (k == 0) round.MoveTo(at); else round.LineTo(at);
                }
            canvas.Save();
            canvas.ClipPath(round, SKClipOperation.Intersect, true);
            var box = rig.Layers.First(l => l.Name == "face").Box;
            Draw(canvas, "parts/face", new Rect(box.Left, box.Top, box.Width, box.Height), seen, "face");
            canvas.Restore();
        }
        Eyes(canvas, rig, seen);
        Shut(canvas);
    }

    private void Eyes(SKCanvas canvas, Rig rig, float seen)
    {
        var open = false;
        foreach (var (layer, box) in rig.Layers)
        {
            var kind = rig.KindOf(layer);
            if (kind is not ("eye" or "iris")) continue;
            if (open && kind != "iris") { canvas.Restore(); open = false; }
            if (layer.StartsWith("white_", StringComparison.Ordinal))
            {
                // an iris is seen only where the white of its eye is
                var middle = OnScreen(rig.Move(layer, new(box.MidX, box.MidY), pose));
                var reach = (float)(place.Width / cut.Width) * 40;
                using var faint = new SKPaint { Color = SKColors.White.WithAlpha((byte)Math.Round(255 * seen)) };
                canvas.SaveLayer(new SKRect(middle.X - reach, middle.Y - reach, middle.X + reach, middle.Y + reach), faint);
                open = true;
            }
            var lid = MathF.Max(pose.Blink, layer.EndsWith("_l", StringComparison.Ordinal) ? -pose.Wink : pose.Wink);
            var much = layer.StartsWith("lash_", StringComparison.Ordinal) ? seen * (1 - Math.Clamp((lid - 0.04f) / 0.14f, 0, 1)) : 1;       // a falling lid brings its own lashes
            if (much > 0.01f) Draw(canvas, "parts/" + layer, new Rect(box.Left, box.Top, box.Width, box.Height), much, layer, kind == "iris" ? SKBlendMode.SrcATop : SKBlendMode.SrcOver);
        }
        if (open) canvas.Restore();
    }

    private void Faces(SKCanvas canvas)
    {
        Mood(canvas);
        Shut(canvas);
    }

    private void Mood(SKCanvas canvas)
    {
        // The faces lie on the same net. To go back to "off", which is the picture itself, the old face fades instead.
        bool had = Has(before), has = Has(look);
        if (part < 1 && had) Draw(canvas, before, worn.FaceRect, has ? 1 : 1 - part);
        if (has) Draw(canvas, look, worn.FaceRect, part);
    }

    private void Shut(SKCanvas canvas)
    {
        if (pose.Blink > 0 || MathF.Abs(pose.Wink) > 0.02f)
        {
            Lids(canvas);
            if (_rig is null) Draw(canvas, "fringe", worn.FaceRect, 1);                      // in layers the fringe lies in front anyway
        }
    }

    private SKPoint OnScreen(SKPoint to)
    {
        double scale = place.Width / cut.Width, foot = place.Bottom, x = place.X + (to.X - cut.X) * scale, y = place.Y + (to.Y - cut.Y) * scale;
        // a hop: up in the air, and wider while she lands
        if (pose.Hop > 0) y -= pose.Hop * place.Height;
        else if (pose.Hop < 0) (x, y) = (place.Center.X + (x - place.Center.X) * (1 - pose.Hop * 0.5), foot - (foot - y) * (1 + pose.Hop));
        return new SKPoint((float)x, (float)y);
    }

    /// <summary>The lids are drawn, not bent out of the picture: skin comes down over each eye with the lashes at its edge, and nothing else moves.</summary>
    private void Lids(SKCanvas canvas)
    {
        if (!worn.Eyes.TryGetValue(look, out var eyes)) return;
        if (_rig is not null)
        {
            DrawnLid(canvas, _rig, "blink_l", _rig.LeftEye.At, eyes.Left, MathF.Max(pose.Blink, -pose.Wink));
            DrawnLid(canvas, _rig, "blink_r", _rig.RightEye.At, eyes.Right, MathF.Max(pose.Blink, pose.Wink));
            return;
        }
        const float half = 21.5f, step = 2.15f;
        var (skin, lash) = Wardrobe.Lid(worn);
        var tilt = MathF.Atan2((float)(eyes.Right.Y - eyes.Left.Y), (float)(eyes.Right.X - eyes.Left.X));
        var (sin, cos) = MathF.SinCos(tilt);
        var size = (float)(place.Width / cut.Width);
        foreach (var (eye, outer) in new[] { (eyes.Left, -1), (eyes.Right, 1) })
        {
            SKPoint At(float x, float y) => OnScreen(Bend(new((float)eye.X + x * cos - y * sin, (float)eye.Y + x * sin + y * cos), look));
            float Upper(float x) => -16.5f + 11 * (x / half) * (x / half);
            float Lower(float x) => 11.5f - 7 * (x / half) * (x / half);
            var shut = Math.Clamp(MathF.Max(pose.Blink, pose.Wink * outer), 0, 1);
            if (shut < 0.02f) continue;
            float Edge(float x) => Upper(x) + (Lower(x) - Upper(x)) * shut;
            using var lid = new SKPath();
            using var line = new SKPath();
            for (var x = -half; x <= half + 0.01f; x += step) if (x == -half) lid.MoveTo(At(x, Upper(x) - 2.5f)); else lid.LineTo(At(x, Upper(x) - 2.5f));
            for (var x = half; x >= -half - 0.01f; x -= step) lid.LineTo(At(x, Edge(x) + 0.8f));
            lid.Close();
            // thick in the middle, fine at the inner end, and a small lash beyond the outer one
            for (var x = -half; x <= half + 0.01f; x += step) if (x == -half) line.MoveTo(At(x, Edge(x))); else line.LineTo(At(x, Edge(x)));
            line.LineTo(outer > 0 ? At(half + 3.5f, Edge(half) - 3) : At(half - 1, Edge(half) + 0.8f));
            for (var x = half; x >= -half - 0.01f; x -= step)
            {
                var thick = (1 - x / half * (x / half)) * 2.7f + (x * outer > 0 ? 0.9f : 0.1f);
                line.LineTo(At(x, Edge(x) + thick));
            }
            if (outer < 0) line.LineTo(At(-half - 3.5f, Edge(half) - 3));
            line.Close();
            using var paint = new SKPaint { Color = skin, IsAntialias = true };
            using var soft = SKMaskFilter.CreateBlur(SKBlurStyle.Normal, MathF.Max(0.3f, 0.9f * size));
            paint.MaskFilter = soft;
            canvas.DrawPath(lid, paint);
            paint.MaskFilter = null;
            paint.Color = lash;
            canvas.DrawPath(line, paint);
        }
    }

    /// <summary>A lid from the thirty drawn ones. It lies on the eye and goes wherever the eye goes; below its edge her own iris is still seen.</summary>
    private void DrawnLid(SKCanvas canvas, Rig rig, string sheet, SKPoint at, Point eye, float shut)
    {
        if (shut < 0.02f) return;
        var (first, second, part) = rig.Lid(Math.Min(shut, 1));
        // the eyes of the other moods lie a few pixels beside those of the resting face, for which the lids were drawn
        var home = worn.Eyes["off"];
        var rest = at.X < 405 ? home.Left : home.Right;
        SKPoint aside = new((float)(eye.X - rest.X), (float)(eye.Y - rest.Y));
        var place_ = Rig.LidPlace;
        SKPoint At(float x, float y) => OnScreen(rig.Move("eye", new(at.X + x, at.Y + y), pose) + aside);
        SKPoint[] corners = [At(place_.Left, place_.Top), At(place_.Right, place_.Top), At(place_.Left, place_.Bottom), At(place_.Right, place_.Bottom)];
        var picture = Wardrobe.Picture(worn, sheet);
        using var shader = picture.ToShader(SKShaderTileMode.Clamp, SKShaderTileMode.Clamp, Smooth);
        using var paint = new SKPaint { Shader = shader, IsAntialias = true };
        foreach (var (cell, much) in new[] { (first, 1f), (second, part) })
        {
            if (much <= 0.01f) continue;
            float w = place_.Width * 2, h = place_.Height * 2, x = cell % 6 * w, y = cell / 6 * h;
            var clear = SKColors.White.WithAlpha((byte)Math.Round(255 * much));
            using var net = SKVertices.CreateCopy(SKVertexMode.TriangleStrip, corners, [new(x + 1, y + 1), new(x + w - 1, y + 1), new(x + 1, y + h - 1), new(x + w - 1, y + h - 1)], [clear, clear, clear, clear], null);
            canvas.DrawVertices(net, SKBlendMode.Modulate, paint);
        }
    }

    private static bool Has(string mood) => Array.IndexOf(Wardrobe.Moods, mood) >= 0;

    private void Draw(SKCanvas canvas, string name, Rect area, float opacity, string layer = "head", SKBlendMode blend = SKBlendMode.SrcOver, string kind = "fine")
    {
        var large = _rig is not null && name.StartsWith("parts/", StringComparison.Ordinal) ? Wardrobe.Fine(worn, name[6..], kind) : null;
        if (large is null && kind != "fine") return;
        var picture = large ?? Wardrobe.Picture(worn, name);
        var finer = large is null ? 1f : large.Width / (float)area.Width;
        var (xs, ys) = (Lines(area.X, area.Right, worn.FaceAt.X), Lines(area.Y, area.Bottom, worn.FaceAt.Y));
        int w = xs.Count, h = ys.Count;
        var (points, texture, colors) = (new SKPoint[w * h], new SKPoint[w * h], new SKColor[w * h]);
        var whole = name == "figure";
        var (dx, dy) = whole ? (0f, 0f) : ((float)area.X, (float)area.Y);
        for (var j = 0; j < h; j++)
        for (var i = 0; i < w; i++)
        {
            var at = new SKPoint(xs[i], ys[j]);
            var to = name.StartsWith("parts/", StringComparison.Ordinal) ? _rig!.Move(layer, at, pose) : Bend(at, whole ? "off" : name);
            var n = j * w + i;
            points[n] = OnScreen(to);
            texture[n] = new SKPoint((at.X - dx) * finer, (at.Y - dy) * finer);
            var down = (at.Y - cut.Y) / cut.Height;
            var strength = opacity * (fades && _rig is null ? Math.Clamp((1 - down) / 0.26, 0, 1) : 1);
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
        using var paint = new SKPaint { Shader = shader, IsAntialias = true, BlendMode = blend };
        canvas.DrawVertices(net, SKBlendMode.Modulate, paint);
    }

    /// <summary>The lines of the net: every 7 pixels near the face, every 22 elsewhere.</summary>
    private static List<float> Lines(double from, double to, double face)
    {
        var lines = new List<float> { (float)from };
        while (lines[^1] < to - 0.01)
        {
            var near = Math.Abs(lines[^1] - face) < 96;
            var next = lines[^1] + (!near ? 22f : 7f);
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
    internal SKPoint Bend(SKPoint p, string face = "off", string layer = "head")
    {
        if (_rig is not null && layer is not ("head" or "face")) return _rig.Move(layer, p, pose);
        var (f, t, life) = (worn.FaceAt, pose.Time, pose.Life);
        float fx = (float)f.X, fy = (float)f.Y, x = p.X, y = p.Y;
        float ox = p.X - fx, oy = p.Y - fy;

        // eyes: each iris slides as a whole and keeps its size, so that both stay equally big
        if (worn.Eyes.TryGetValue(face, out var eyes))
        {
            var gaze = pose.Gaze ?? pose.Look;
            foreach (var eye in (ReadOnlySpan<Point>)[eyes.Left, eyes.Right])
            {
                float ex = p.X - (float)eye.X, ey = p.Y - (float)eye.Y;
                var iris = Soft(MathF.Sqrt(ex * ex + ey * ey * 0.7f), 11, 22);
                x += gaze.X * 2.6f * iris;
                y += gaze.Y * 1.5f * iris;
            }
        }
        if (pose.Talk > 0)
        {
            float mx = p.X - (float)worn.Mouth.X, my = p.Y - (float)worn.Mouth.Y;
            y += (my + 5) * pose.Talk * 0.4f * Soft(MathF.Sqrt(mx * mx * 0.6f + my * my), 5, 22);
        }

        if (_rig is not null) {
            // the place on the head decides how far it turns, not where the iris has slid to
            var turned = _rig.Turned(p, pose, worn.Eyes.TryGetValue(face, out var set) ? set : null, worn.Mouth);
            return _rig.Carried(new SKPoint(x, y) + turned, pose);
        }

        // She turns: what is near goes with the look, what is far behind goes the other way, and the feet stay where they are.
        // The head as a whole hardly leaves its place, so it is not pulled off the body.
        var up = Math.Clamp((900 - oy) / 900, 0, 1);
        var turn = 0.25f + 0.75f * up * up * (3 - 2 * up);
        var near = _relief.At(p.X, p.Y) - 0.52f;
        x += pose.Look.X * 22 * near * turn;
        y += pose.Look.Y * 12 * near * turn;
        // and she leans a very little into it
        var bow = Math.Clamp((430 - oy) / 480, 0, 1);
        var lean = bow * bow * (3 - 2 * bow);
        x += pose.Look.X * 2.5f * lean;
        y += pose.Look.Y * 1.2f * lean;
        var tilt = (pose.Tilt * 0.6f + pose.Look.X * 0.012f + MathF.Sin(t * 0.9f) * 0.008f * life) * lean;
        float nx = x - fx, ny = y - (fy + 210);
        x += -ny * tilt;
        y += nx * tilt;

        // breath: the chest rises, the shoulders with it
        var breath = MathF.Sin(t * 1.7f) * life;
        var chest = Soft(MathF.Sqrt(ox * ox * 0.6f + (oy - 185) * (oy - 185)), 40, 210);
        y -= breath * 2.6f * chest;
        x += ox * breath * 0.007f * chest;

        // hair and cloth: the further out and down, the freer
        var free = Math.Clamp((MathF.Abs(ox) - 85) / 230, 0, 1) * Math.Clamp((oy + 40) / 260, 0, 1);
        var side = ox < 0 ? 0f : 1.4f;
        x += ((MathF.Sin(t * 1.35f - p.Y * 0.014f + side) * 5f + MathF.Sin(t * 2.1f - p.Y * 0.031f + p.X * 0.013f + side) * 3f) * life + pose.Lag.X * 24) * free;
        y += (MathF.Cos(t * 1.2f - p.X * 0.012f + side) * 3.5f * life + pose.Lag.Y * 12) * free;
        var skirt = Math.Clamp((oy - 330) / 420, 0, 1) * (1 - 0.8f * Soft(MathF.Abs(ox), 30, 110) * Math.Clamp((oy - 800) / 60, 0, 1));
        x += ((MathF.Sin(t * 1.05f + p.X * 0.009f - p.Y * 0.006f) * 4.5f + MathF.Sin(t * 1.7f + p.X * 0.021f - p.Y * 0.011f) * 2f) * life + pose.Lag.X * 18) * skirt;
        y += MathF.Sin(t * 1.3f + p.X * 0.019f) * 3f * life * skirt;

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
