using Avalonia;
using Avalonia.Controls;
using Avalonia.Media;
using Avalonia.Media.Imaging;
using Avalonia.Threading;

namespace Userdive.App.Controls;

/// <summary>
/// 澪汐, the assistant herself. Her face tells what is going on; small signs beside her tell it again for a small picture.
/// Part: full (from head to foot), bust (to the waist, fading out), face (in a circle).
/// </summary>
public sealed class Figure : Control
{
    public static readonly StyledProperty<string> LookProperty = AvaloniaProperty.Register<Figure, string>(nameof(Look), "off");
    public static readonly StyledProperty<int> LoudProperty = AvaloniaProperty.Register<Figure, int>(nameof(Loud));
    public static readonly StyledProperty<string> PartProperty = AvaloniaProperty.Register<Figure, string>(nameof(Part), "bust");
    public static readonly StyledProperty<string> OutfitProperty = AvaloniaProperty.Register<Figure, string>(nameof(Outfit), "");
    public static readonly StyledProperty<bool> IsCalmProperty = AvaloniaProperty.Register<Figure, bool>(nameof(IsCalm), inherits: true);
    public static readonly StyledProperty<Color> InkProperty = AvaloniaProperty.Register<Figure, Color>(nameof(Ink), Color.Parse("#161B33"));
    public static readonly StyledProperty<Color> GroundProperty = AvaloniaProperty.Register<Figure, Color>(nameof(Ground), Color.Parse("#F7F8FC"));
    public static readonly StyledProperty<Color> AccentProperty = AvaloniaProperty.Register<Figure, Color>(nameof(Accent), Color.Parse("#5B4BFF"));

    private const double Fade = 0.22;                // seconds from one face to the next
    private static readonly IBrush Below = new LinearGradientBrush
    {
        StartPoint = new RelativePoint(0, 0, RelativeUnit.Relative), EndPoint = new RelativePoint(0, 1, RelativeUnit.Relative),
        GradientStops = { new GradientStop(Colors.White, 0.74), new GradientStop(Colors.Transparent, 1) },
    }.ToImmutable();

    private readonly DispatcherTimer _timer = new(DispatcherPriority.Render);
    private readonly DateTime _born = DateTime.UtcNow;
    private string _before = "off";
    private double _changedAt = -10;
    private bool _inView = true;
    private Vector _lean, _wanted;

    static Figure() => AffectsRender<Figure>(LookProperty, LoudProperty, PartProperty, OutfitProperty, IsCalmProperty, InkProperty, GroundProperty, AccentProperty);

    public Figure()
    {
        RenderOptions.SetBitmapInterpolationMode(this, BitmapInterpolationMode.HighQuality);
        _timer.Tick += (_, _) =>
        {
            if (!_inView || !IsEffectivelyVisible) return;
            _lean += (_wanted - _lean) * 0.12;
            InvalidateVisual();
        };
        EffectiveViewportChanged += (_, e) => _inView = e.EffectiveViewport.Intersects(new Rect(Bounds.Size));
    }

    /// <summary>off | listening | thinking | acting | paused | ask | halted | speaking | gone</summary>
    public string Look { get => GetValue(LookProperty); set => SetValue(LookProperty, value); }
    /// <summary>How loud it is at the microphone, 0 to 4.</summary>
    public int Loud { get => GetValue(LoudProperty); set => SetValue(LoudProperty, value); }
    public string Part { get => GetValue(PartProperty); set => SetValue(PartProperty, value); }
    /// <summary>One outfit for this picture only; empty: what she wears now.</summary>
    public string Outfit { get => GetValue(OutfitProperty); set => SetValue(OutfitProperty, value); }
    /// <summary>Stands still, for whoever does not like things that move.</summary>
    public bool IsCalm { get => GetValue(IsCalmProperty); set => SetValue(IsCalmProperty, value); }
    public Color Ink { get => GetValue(InkProperty); set => SetValue(InkProperty, value); }
    public Color Ground { get => GetValue(GroundProperty); set => SetValue(GroundProperty, value); }
    public Color Accent { get => GetValue(AccentProperty); set => SetValue(AccentProperty, value); }

    private double Now => (DateTime.UtcNow - _born).TotalSeconds;

    /// <summary>She leans a little towards a point, given in the coordinates of this control.</summary>
    public void Watch(Point at)
    {
        Vector way = at - new Point(Bounds.Width / 2, Bounds.Height / 2);
        _wanted = way / Math.Max(1, way.Length) * Math.Min(1, way.Length / 400);
    }

    protected override void OnAttachedToVisualTree(VisualTreeAttachmentEventArgs e)
    {
        base.OnAttachedToVisualTree(e);
        Wardrobe.Changed += InvalidateVisual;
        Pace();
    }

    protected override void OnDetachedFromVisualTree(VisualTreeAttachmentEventArgs e)
    {
        base.OnDetachedFromVisualTree(e);
        Wardrobe.Changed -= InvalidateVisual;
        _timer.Stop();
    }

    protected override void OnPropertyChanged(AvaloniaPropertyChangedEventArgs change)
    {
        base.OnPropertyChanged(change);
        if (change.Property == LookProperty) (_before, _changedAt) = (change.GetOldValue<string>(), Now);
        if (change.Property == LookProperty || change.Property == IsCalmProperty) Pace();
    }

    /// <summary>She is on the screen all day: quiet moods are drawn less often.</summary>
    private void Pace()
    {
        _timer.Interval = TimeSpan.FromMilliseconds(Look is "off" or "paused" or "halted" or "gone" ? 50 : 33);
        if (IsCalm || TopLevel.GetTopLevel(this) is null) _timer.Stop(); else _timer.Start();
    }

    // ---------------------------------------------------------------- drawing
    private static Rect Cut(string part, Outfit o) => part switch
    {
        "full" => new Rect(Controls.Outfit.Whole),
        "face" => new Rect(o.FaceAt.X - 128, o.FaceAt.Y - 146, 256, 256),
        _ => new Rect(o.FaceAt.X - 200, o.FaceAt.Y - 188, 400, 400),
    };

    protected override Size MeasureOverride(Size available)
    {
        var cut = Cut(Part, Wardrobe.All[0]);
        var scale = Math.Min(double.IsInfinity(available.Width) ? double.MaxValue : available.Width / cut.Width,
                             double.IsInfinity(available.Height) ? double.MaxValue : available.Height / cut.Height);
        return cut.Size * (scale == double.MaxValue ? 0.5 : scale);
    }

    private static double Wave(double t, double period, double phase = 0) => Math.Sin((t / period + phase) * Math.Tau);

    public override void Render(DrawingContext c)
    {
        var worn = Outfit == "" ? Wardrobe.Worn : Wardrobe.Find(Outfit);
        var cut = Cut(Part, worn);
        var scale = Math.Min(Bounds.Width / cut.Width, Bounds.Height / cut.Height);
        if (scale <= 0) return;
        var size = cut.Size * scale;
        var place = new Rect((Bounds.Width - size.Width) / 2, Part == "full" ? Bounds.Height - size.Height : (Bounds.Height - size.Height) / 2, size.Width, size.Height);
        double t = IsCalm ? 0 : Now, part = IsCalm ? 1 : Math.Clamp((Now - _changedAt) / Fade, 0, 1);

        if (Part == "face")
        {
            c.DrawEllipse(new SolidColorBrush(Accent, 0.16), null, place.Center, size.Width / 2, size.Height / 2);
            using (c.PushGeometryClip(new EllipseGeometry(place))) Draw(c, worn, cut, place, scale, part);
        }
        else
        {
            if (Look == "listening") Sound(c, place, t);
            var lively = Look is "acting" or "listening" or "speaking";
            var breath = 1 + (IsCalm ? 0 : Wave(t, lively ? 2.2 : 4.2) * (Part == "full" ? 0.004 : 0.007));
            var sway = IsCalm ? default : new Vector(Wave(t, 7) * size.Width * 0.004, 0) + new Vector(_lean.X, _lean.Y * 0.4) * size.Width * 0.012;
            var foot = Matrix.CreateTranslation(-place.Center.X, -place.Bottom) * Matrix.CreateScale(1, breath) * Matrix.CreateTranslation(place.Center.X + sway.X, place.Bottom + sway.Y);
            using (c.PushTransform(foot))
            {
                if (Part == "full") Draw(c, worn, cut, place, scale, part);
                else using (c.PushOpacityMask(Below, place)) Draw(c, worn, cut, place, scale, part);
            }
        }
        if (Part != "full" && size.Width >= 60) Sign(c, place, t);
    }

    private void Draw(DrawingContext c, Outfit worn, Rect cut, Rect place, double scale, double part)
    {
        var seen = cut.Intersect(new Rect(Controls.Outfit.Whole));               // the cut may reach over the edge of the picture
        Rect On(Rect r) => new(place.X + (r.X - cut.X) * scale, place.Y + (r.Y - cut.Y) * scale, r.Width * scale, r.Height * scale);
        c.DrawImage(Wardrobe.Picture(worn, "figure"), seen, On(seen));
        if (part < 1) Mood(_before, 1);
        Mood(Look, part);

        void Mood(string look, double strength)
        {
            // "off" is the picture itself: to come back to it, the old face goes instead
            if (Array.IndexOf(Wardrobe.Moods, look) < 0) return;
            var opacity = look == _before && part < 1 && Array.IndexOf(Wardrobe.Moods, Look) < 0 ? 1 - part : strength;
            using (c.PushOpacity(opacity))
            {
                var picture = Wardrobe.Picture(worn, look);
                c.DrawImage(picture, new Rect(picture.Size), On(worn.FaceRect));
            }
        }
    }

    private void Sound(DrawingContext c, Rect place, double t)
    {
        var (middle, r) = (place.Center, Math.Min(place.Width, place.Height) * 0.36);
        for (var i = 0; i < 3; i++)
        {
            var part = (t * 0.7 + i / 3.0) % 1;
            c.DrawEllipse(null, new Pen(new SolidColorBrush(Accent, (1 - part) * (0.18 + Loud * 0.10)), 2.5), middle, r * (1 + part * 0.36), r * (1 + part * 0.36));
        }
    }

    /// <summary>Beside her head, for small sizes: the face alone would be too small to read.</summary>
    private void Sign(DrawingContext c, Rect place, double t)
    {
        IBrush ink = new SolidColorBrush(Ink), ground = new SolidColorBrush(Ground), accent = new SolidColorBrush(Accent);
        var unit = place.Width / 120;
        using var _ = c.PushTransform(Matrix.CreateScale(unit, unit) * Matrix.CreateTranslation(place.X, place.Y));
        var at = new Point(101, 27);
        var line = new Pen(ground, 3, lineCap: PenLineCap.Round, lineJoin: PenLineJoin.Round);
        switch (Look)
        {
            case "thinking":
                for (var i = 0; i < 3; i++) c.DrawEllipse(accent, null, new Point(91 + i * 9, 25 - i * 5 + Wave(t, 1.2, -i * 0.16) * 2), 2 + i, 2 + i);
                break;
            case "acting":
                foreach (var (x, y, phase) in ((double, double, double)[])[(17, 26, 0), (103, 20, 0.35), (111, 44, 0.7)])
                    Star(c, accent, new Point(x, y), 4 + Math.Abs(Wave(t, 1.3, phase)) * 3.5);
                break;
            case "paused":
                Disc();
                c.DrawLine(line, at + new Vector(-3.4, -4.4), at + new Vector(-3.4, 4.4));
                c.DrawLine(line, at + new Vector(3.4, -4.4), at + new Vector(3.4, 4.4));
                break;
            case "halted":
                Disc();
                c.DrawRectangle(ground, null, new RoundedRect(new Rect(at.X - 4.6, at.Y - 4.6, 9.2, 9.2), 1.8));
                break;
            case "ask":
                Disc();
                var hook = new StreamGeometry();
                using (var g = hook.Open())
                {
                    g.BeginFigure(at + new Vector(-3.6, -3), false);
                    g.CubicBezierTo(at + new Vector(-3.6, -8.6), at + new Vector(4.4, -8), at + new Vector(3.6, -3));
                    g.QuadraticBezierTo(at + new Vector(3.2, -0.8), at + new Vector(0, 1.4));
                    g.EndFigure(false);
                }
                c.DrawGeometry(null, new Pen(ground, 2.8, lineCap: PenLineCap.Round), hook);
                c.DrawEllipse(ground, null, at + new Vector(0, 6), 1.8, 1.8);
                break;
            case "gone":
                foreach (var (x, y, s) in ((double, double, double)[])[(94, 30, 5), (105, 17, 7)])
                {
                    var z = new StreamGeometry();
                    using (var g = z.Open())
                    {
                        g.BeginFigure(new Point(x - s / 2, y - s / 2), false);
                        g.LineTo(new Point(x + s / 2, y - s / 2));
                        g.LineTo(new Point(x - s / 2, y + s / 2));
                        g.LineTo(new Point(x + s / 2, y + s / 2));
                        g.EndFigure(false);
                    }
                    c.DrawGeometry(null, new Pen(ink, 2.4, lineCap: PenLineCap.Round, lineJoin: PenLineJoin.Round), z);
                }
                break;
        }

        void Disc() => c.DrawEllipse(ink, new Pen(ground, 2.4), at, 11.5, 11.5);
    }

    private static void Star(DrawingContext c, IBrush brush, Point at, double size)
    {
        var g = new StreamGeometry();
        using (var o = g.Open())
        {
            o.BeginFigure(at + new Vector(0, -size), true);
            foreach (var (x, y) in ((double, double)[])[(1, 0), (0, 1), (-1, 0), (0, -1)]) o.QuadraticBezierTo(at, at + new Vector(x, y) * size);
            o.EndFigure(true);
        }
        c.DrawGeometry(brush, null, g);
    }
}
