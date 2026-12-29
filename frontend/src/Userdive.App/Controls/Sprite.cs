using Avalonia;
using Avalonia.Controls;
using Avalonia.Media;
using Avalonia.Threading;

namespace Userdive.App.Controls;

/// <summary>
/// The small diver of 0.1.0, still drawn where there is no picture of 聆汐. Its face and hands tell what is
/// going on. Drawn from code in three colours, so it is sharp at any size and follows the theme.
/// </summary>
public sealed class Sprite : Control
{
    public static readonly StyledProperty<string> LookProperty = AvaloniaProperty.Register<Sprite, string>(nameof(Look), "off");
    public static readonly StyledProperty<int> LoudProperty = AvaloniaProperty.Register<Sprite, int>(nameof(Loud));
    public static readonly StyledProperty<bool> IsCalmProperty = AvaloniaProperty.Register<Sprite, bool>(nameof(IsCalm), inherits: true);
    public static readonly StyledProperty<double> MomentProperty = AvaloniaProperty.Register<Sprite, double>(nameof(Moment), double.NaN);
    public static readonly StyledProperty<Color> InkProperty = AvaloniaProperty.Register<Sprite, Color>(nameof(Ink), Color.Parse("#161B33"));
    public static readonly StyledProperty<Color> GroundProperty = AvaloniaProperty.Register<Sprite, Color>(nameof(Ground), Color.Parse("#F7F8FC"));
    public static readonly StyledProperty<Color> AccentProperty = AvaloniaProperty.Register<Sprite, Color>(nameof(Accent), Color.Parse("#5B4BFF"));

    private const double Side = 120;
    private readonly DispatcherTimer _timer = new(DispatcherPriority.Render);
    private readonly DateTime _born = DateTime.UtcNow;
    private Vector _gaze, _wanted;
    private double _changedAt = -10;
    private bool _inView = true;

    static Sprite()
    {
        AffectsRender<Sprite>(LookProperty, LoudProperty, IsCalmProperty, MomentProperty, InkProperty, GroundProperty, AccentProperty);
    }

    public Sprite()
    {
        _timer.Tick += (_, _) =>
        {
            if (!_inView || !IsEffectivelyVisible) return;
            _gaze += (_wanted - _gaze) * 0.25;
            InvalidateVisual();
        };
        EffectiveViewportChanged += (_, e) => _inView = e.EffectiveViewport.Intersects(new Rect(Bounds.Size));
        Pace();
    }

    /// <summary>off | listening | thinking | acting | paused | ask | halted | speaking | gone</summary>
    public string Look { get => GetValue(LookProperty); set => SetValue(LookProperty, value); }
    /// <summary>How loud it is at the microphone, 0 to 4.</summary>
    public int Loud { get => GetValue(LoudProperty); set => SetValue(LoudProperty, value); }
    /// <summary>Stands still, for whoever does not like things that move.</summary>
    public bool IsCalm { get => GetValue(IsCalmProperty); set => SetValue(IsCalmProperty, value); }
    /// <summary>A fixed moment in seconds, for pictures.</summary>
    public double Moment { get => GetValue(MomentProperty); set => SetValue(MomentProperty, value); }
    public Color Ink { get => GetValue(InkProperty); set => SetValue(InkProperty, value); }
    public Color Ground { get => GetValue(GroundProperty); set => SetValue(GroundProperty, value); }
    public Color Accent { get => GetValue(AccentProperty); set => SetValue(AccentProperty, value); }

    /// <summary>Look towards a point, given in the coordinates of this control.</summary>
    public void Watch(Point at)
    {
        Vector way = at - new Point(Bounds.Width / 2, Bounds.Height / 2);
        var far = Math.Max(1, way.Length);
        _wanted = way / far * Math.Min(3.4, far / 60);
    }

    protected override void OnAttachedToVisualTree(VisualTreeAttachmentEventArgs e)
    {
        base.OnAttachedToVisualTree(e);
        Pace();
    }

    protected override void OnDetachedFromVisualTree(VisualTreeAttachmentEventArgs e)
    {
        base.OnDetachedFromVisualTree(e);
        _timer.Stop();
    }

    protected override void OnPropertyChanged(AvaloniaPropertyChangedEventArgs change)
    {
        base.OnPropertyChanged(change);
        if (change.Property == LookProperty) _changedAt = Now;
        if (change.Property == LookProperty || change.Property == IsCalmProperty || change.Property == MomentProperty) Pace();
    }

    private double Now => (DateTime.UtcNow - _born).TotalSeconds;

    /// <summary>It is on the screen all day: quiet moods are drawn less often.</summary>
    private void Pace()
    {
        var still = IsCalm || !double.IsNaN(Moment);
        _timer.Interval = TimeSpan.FromMilliseconds(Look is "off" or "paused" or "halted" or "gone" ? 50 : 33);
        if (still || TopLevel.GetTopLevel(this) is null) _timer.Stop(); else _timer.Start();
        InvalidateVisual();
    }

    protected override Size MeasureOverride(Size available) => new(
        double.IsInfinity(available.Width) ? Side : available.Width, double.IsInfinity(available.Height) ? Side : available.Height);

    // ---------------------------------------------------------------- drawing, in a square of 120
    public override void Render(DrawingContext c)
    {
        var scale = Math.Min(Bounds.Width, Bounds.Height) / Side;
        if (scale <= 0) return;
        var moment = !double.IsNaN(Moment) ? Moment : IsCalm ? 0.6 : Now;
        var since = !double.IsNaN(Moment) || IsCalm ? 10 : Now - _changedAt;
        using var _ = c.PushTransform(Matrix.CreateScale(scale, scale)
                                      * Matrix.CreateTranslation((Bounds.Width - Side * scale) / 2, (Bounds.Height - Side * scale) / 2));
        Draw(c, moment, since);
    }

    private static double Wave(double t, double period, double phase = 0) => Math.Sin((t / period + phase) * Math.Tau);

    private void Draw(DrawingContext c, double t, double since)
    {
        var look = Look;
        IBrush ink = new SolidColorBrush(Ink), ground = new SolidColorBrush(Ground), accent = new SolidColorBrush(Accent);
        var bright = Mix(Accent, Ground, 0.28);
        var body = new LinearGradientBrush
        {
            StartPoint = new RelativePoint(0.3, 0, RelativeUnit.Relative), EndPoint = new RelativePoint(0.7, 1, RelativeUnit.Relative),
            GradientStops = { new GradientStop(bright, 0), new GradientStop(Accent, 0.72) },
        };

        var lively = look is "acting" or "listening" or "speaking";
        var bob = Wave(t, lively ? 1.1 : 3.2) * (look is "halted" or "gone" ? 0 : lively ? 1.8 : 1.4);
        var pop = since < 0.5 ? Math.Exp(-since * 7) * Math.Sin(since * 22) * 0.10 : 0;       // a little spring at every change
        var breath = 1 + Wave(t, 3.2) * 0.012;
        var tilt = look switch { "ask" => 7 + Wave(t, 2.4) * 2, "thinking" => -5 + Wave(t, 3) * 2, "speaking" => Wave(t, 1.4) * 2.5, _ => 0 };

        c.DrawEllipse(new SolidColorBrush(Ink, 0.10), null, new Point(60, 113), 25 - bob, 3);
        if (look == "listening") Sound(c, t);

        using (c.PushTransform(Matrix.CreateTranslation(-60, -104) * Matrix.CreateScale((1 - pop) / breath, (1 + pop) * breath)
                               * Matrix.CreateRotation(tilt * Math.PI / 180) * Matrix.CreateTranslation(60, 104 + bob)))
        {
            foreach (var x in (double[])[46, 74]) c.DrawEllipse(accent, null, new Point(x, 103), 8.5, 5);

            var perk = look switch { "listening" => 5 + Loud * 0.8, "ask" => 3, "halted" or "gone" => -7, "paused" => -4, _ => Wave(t, 3.2) * 0.8 };
            Ear(c, body, ground, -1, perk);
            Ear(c, body, ground, 1, look == "ask" ? -5 : perk);
            Antenna(c, accent, ground, t, lively);

            c.DrawEllipse(body, null, new Point(60, 66), 42, 39);
            c.DrawEllipse(new SolidColorBrush(Ground, 0.22), null, new Point(43, 38), 9, 4.2);
            c.DrawRectangle(ground, null, new RoundedRect(new Rect(27, 45, 66, 41), 20.5));
            Face(c, look, t, ink, ground);
            Hands(c, look, t, accent, ground);
        }
        Badge(c, look, t, ink, ground, accent);
    }

    private static void Ear(DrawingContext c, IBrush body, IBrush inner, int side, double perk)
    {
        double X(double x) => 60 + side * x;
        var pen = new Pen(body, 7, lineCap: PenLineCap.Round, lineJoin: PenLineJoin.Round);
        c.DrawGeometry(body, pen, Shape([new(X(33), 46), new(X(38), 23 - perk), new(X(16), 31)]));
        using (c.PushOpacity(0.45))
            c.DrawGeometry(inner, new Pen(inner, 3, lineJoin: PenLineJoin.Round), Shape([new(X(32), 38), new(X(35), 27 - perk), new(X(25), 32)]));
    }

    private static void Antenna(DrawingContext c, IBrush accent, IBrush ground, double t, bool lively)
    {
        var sway = Wave(t, lively ? 0.9 : 2.6) * 3;
        var tip = new Point(64 + sway, 13);
        var line = new StreamGeometry();
        using (var g = line.Open())
        {
            g.BeginFigure(new Point(60, 30), false);
            g.QuadraticBezierTo(new Point(58, 20), tip);
            g.EndFigure(false);
        }
        c.DrawGeometry(null, new Pen(accent, 3.4, lineCap: PenLineCap.Round), line);
        c.DrawEllipse(ground, new Pen(accent, 3), tip, 4.6, 4.6);
    }

    private void Face(DrawingContext c, string look, double t, IBrush ink, IBrush ground)
    {
        var line = new Pen(ink, 3, lineCap: PenLineCap.Round, lineJoin: PenLineJoin.Round);
        var blink = look is "off" or "listening" or "thinking" or "ask" && t % 4.3 < 0.14;
        var gaze = look == "thinking" ? new Vector(Wave(t, 3) * 2.5, -3.5) : _gaze;
        foreach (var side in (int[])[-1, 1])
        {
            var eye = new Point(60 + side * 14.5, 63) + gaze;
            c.DrawEllipse(new SolidColorBrush(Accent, 0.38), null, new Point(60 + side * 23.5, 73.5), 4.6, 2.6);
            if (look is "paused" or "gone") Curve(c, line, eye + new Vector(-5, 0), eye + new Vector(0, 4), eye + new Vector(5, 0));
            else if (look == "speaking") Curve(c, line, eye + new Vector(-5, 2), eye + new Vector(0, -7), eye + new Vector(5, 2));
            else if (look == "halted")
            {
                c.DrawLine(line, eye + new Vector(-4 * side, -4), eye + new Vector(3 * side, 0));
                c.DrawLine(line, eye + new Vector(3 * side, 0), eye + new Vector(-4 * side, 4));
            }
            else if (blink) c.DrawLine(line, eye + new Vector(-4.5, 1), eye + new Vector(4.5, 1));
            else
            {
                var wide = look == "listening" ? 1.12 : 1;
                c.DrawEllipse(ink, null, eye, 5.6 * wide, 7.8 * wide);
                c.DrawEllipse(ground, null, eye + new Vector(-1.6, -2.9), 2.1, 2.4);
                c.DrawEllipse(ground, null, eye + new Vector(2, 3), 1.1, 1.1);
                if (look == "acting")            // concentrating: the lids come down a little
                    c.DrawLine(new Pen(ink, 3.2, lineCap: PenLineCap.Round), eye + new Vector(-5.4 * side, -6), eye + new Vector(6 * side, -9));
            }
        }

        var mouth = new Point(60, 74);
        if (look == "speaking") c.DrawEllipse(ink, null, mouth + new Vector(0, 1), 4.4, 1.8 + Math.Abs(Wave(t, 0.5)) * 3);
        else if (look is "thinking" or "halted") c.DrawEllipse(ink, null, mouth + new Vector(0, 1.5), 2.3, look == "halted" ? 3 : 2.3);
        else if (look is "gone") c.DrawLine(new Pen(ink, 2.4, lineCap: PenLineCap.Round), mouth + new Vector(-3, 1), mouth + new Vector(3, 1));
        else
        {
            var thin = new Pen(ink, 2.4, lineCap: PenLineCap.Round, lineJoin: PenLineJoin.Round);
            Curve(c, thin, mouth + new Vector(-5.4, -1), mouth + new Vector(-2.7, 4), mouth);
            Curve(c, thin, mouth, mouth + new Vector(2.7, 4), mouth + new Vector(5.4, -1));
        }
    }

    private static void Hands(DrawingContext c, string look, double t, IBrush accent, IBrush ground)
    {
        Point left = new(21, 84), right = new(99, 84);
        switch (look)
        {
            case "listening": (left, right) = (new(17, 50), new(103, 50)); break;                                    // behind the ears
            case "thinking": right = new Point(76, 88 + Wave(t, 1.6)); break;                                         // at the chin
            case "acting": (left, right) = (new(42, 93 + Wave(t, 0.36) * 3), new(78, 93 - Wave(t, 0.36) * 3)); break; // typing
            case "speaking": right = new Point(103, 60 + Wave(t, 0.8) * 5); break;                                    // waving
            case "halted": (left, right) = (new(15, 58), new(105, 58)); break;                                        // hands off
            case "ask": left = new Point(16, 66); break;
        }
        var edge = new Pen(ground, 2.4);
        c.DrawEllipse(accent, edge, left, 8, 8);
        c.DrawEllipse(accent, edge, right, 8, 8);
    }

    private void Sound(DrawingContext c, double t)
    {
        for (var i = 0; i < 3; i++)
        {
            var part = (t * 0.7 + i / 3.0) % 1;
            var strong = (1 - part) * (0.16 + Loud * 0.10);
            c.DrawEllipse(null, new Pen(new SolidColorBrush(Accent, strong), 2.5), new Point(60, 66), 44 + part * 15, 41 + part * 15);
        }
    }

    /// <summary>A sign beside the head. Together with the face it tells the moods apart without any other colour.</summary>
    private static void Badge(DrawingContext c, string look, double t, IBrush ink, IBrush ground, IBrush accent)
    {
        var at = new Point(98, 27);
        var line = new Pen(ground, 3, lineCap: PenLineCap.Round, lineJoin: PenLineJoin.Round);
        switch (look)
        {
            case "thinking":
                for (var i = 0; i < 3; i++) c.DrawEllipse(accent, null, new Point(86 + i * 10, 21 - i * 5 + Wave(t, 1.2, -i * 0.16) * 2), 2 + i, 2 + i);
                break;
            case "acting":
                foreach (var (x, y, phase) in ((double, double, double)[])[(14, 30, 0), (104, 24, 0.35), (110, 52, 0.7)])
                    Star(c, accent, new Point(x, y), 3.5 + Math.Abs(Wave(t, 1.3, phase)) * 3.5);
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
                foreach (var (x, y, s) in ((double, double, double)[])[(92, 30, 4), (102, 17, 6)])
                    c.DrawGeometry(null, new Pen(ink, 2.4, lineCap: PenLineCap.Round, lineJoin: PenLineJoin.Round),
                                   Shape([new(x - s / 2, y - s / 2), new(x + s / 2, y - s / 2), new(x - s / 2, y + s / 2), new(x + s / 2, y + s / 2)], false));
                break;
        }
        return;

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

    private static void Curve(DrawingContext c, IPen pen, Point from, Point over, Point to)
    {
        var g = new StreamGeometry();
        using (var o = g.Open())
        {
            o.BeginFigure(from, false);
            o.QuadraticBezierTo(over, to);
            o.EndFigure(false);
        }
        c.DrawGeometry(null, pen, g);
    }

    private static StreamGeometry Shape(Point[] points, bool closed = true)
    {
        var g = new StreamGeometry();
        using var o = g.Open();
        o.BeginFigure(points[0], closed);
        foreach (var p in points.AsSpan(1)) o.LineTo(p);
        o.EndFigure(closed);
        return g;
    }

    private static Color Mix(Color a, Color b, double part) => Color.FromRgb(
        (byte)(a.R + (b.R - a.R) * part), (byte)(a.G + (b.G - a.G) * part), (byte)(a.B + (b.B - a.B) * part));
}
