using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Interactivity;
using Avalonia.Media;
using Avalonia.Threading;

namespace Userdive.App.Controls;

/// <summary>
/// 澪汐, the assistant herself. Her face tells what is going on; small signs beside her tell it again for a small picture.
/// Part: full (from head to foot), bust (to the waist, fading out), face (in a circle), ball (the same circle with a rim and a sign, for the desktop).
/// </summary>
public sealed class Figure : Control
{
    public static readonly StyledProperty<string> LookProperty = AvaloniaProperty.Register<Figure, string>(nameof(Look), "off");
    public static readonly StyledProperty<int> LoudProperty = AvaloniaProperty.Register<Figure, int>(nameof(Loud));
    public static readonly StyledProperty<string> PartProperty = AvaloniaProperty.Register<Figure, string>(nameof(Part), "bust");
    public static readonly StyledProperty<string> OutfitProperty = AvaloniaProperty.Register<Figure, string>(nameof(Outfit), "");
    public static readonly StyledProperty<bool> IsCalmProperty = AvaloniaProperty.Register<Figure, bool>(nameof(IsCalm), inherits: true);
    public static readonly StyledProperty<bool> IsPaintedProperty = AvaloniaProperty.Register<Figure, bool>(nameof(IsPainted), inherits: true);
    public static readonly StyledProperty<Pose?> StillProperty = AvaloniaProperty.Register<Figure, Pose?>(nameof(Still));
    public static readonly StyledProperty<Color> InkProperty = AvaloniaProperty.Register<Figure, Color>(nameof(Ink), Color.Parse("#161B33"));
    public static readonly StyledProperty<Color> GroundProperty = AvaloniaProperty.Register<Figure, Color>(nameof(Ground), Color.Parse("#F7F8FC"));
    public static readonly StyledProperty<Color> AccentProperty = AvaloniaProperty.Register<Figure, Color>(nameof(Accent), Color.Parse("#5B4BFF"));

    private const double Rim = 0.09;                 // of the ball on each side, for the light and the sign
    private const double Fade = 0.22;                // seconds from one face to the next
    private readonly DispatcherTimer _timer = new(DispatcherPriority.Render) { Interval = TimeSpan.FromMilliseconds(16) };
    private readonly Random _chance = new();
    private readonly DateTime _born = DateTime.UtcNow;
    private string _before = "off", _shown = "off";
    private double _changedAt = -10, _last, _blinkAt = 2, _movedAt, _glanceUntil, _hoppedAt = -10, _playUntil;
    private string _play = "";
    private bool _inView = true;
    private Vector _wanted;
    private readonly Motion _motion = new();
    private Beat[]? _scene;
    private double _sceneAt = 7;                     // when the next scene begins, or this one began
    private double _waveAt = 1.2;                    // when she waves next, or began to
    private Point? _pointer;
    private TopLevel? _top;

    static Figure() => AffectsRender<Figure>(LoudProperty, PartProperty, OutfitProperty, IsCalmProperty, IsPaintedProperty, InkProperty, GroundProperty, AccentProperty, StillProperty);

    public Figure()
    {
        _timer.Tick += (_, _) => Live();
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
    /// <summary>Only the painting with the face that fits, always in the same pose: one or two pictures instead of a hundred layers. For the website, where moving her is too slow.</summary>
    public bool IsPainted { get => GetValue(IsPaintedProperty); set => SetValue(IsPaintedProperty, value); }
    /// <summary>Held in one pose, for pictures.</summary>
    public Pose? Still { get => GetValue(StillProperty); set => SetValue(StillProperty, value); }
    public Color Ink { get => GetValue(InkProperty); set => SetValue(InkProperty, value); }
    public Color Ground { get => GetValue(GroundProperty); set => SetValue(GroundProperty, value); }
    public Color Accent { get => GetValue(AccentProperty); set => SetValue(AccentProperty, value); }

    /// <summary>
    /// The mouse anywhere on the screen, in pixels of the screen, if the system tells: then she looks at it even outside of
    /// our windows. Only the place is read. Without it she looks at the mouse while it is over the window.
    /// </summary>
    public static Func<PixelPoint?>? Mouse { get; set; }

    private double Now => (DateTime.UtcNow - _born).TotalSeconds;

    /// <summary>She was touched: a hop, and another face for a moment.</summary>
    public void Poke(string face = "speaking")
    {
        if (IsCalm || IsPainted) return;
        (_play, _playUntil, _hoppedAt) = (face, Now + 1.3, Now);
        if (Now > _waveAt + Motion.WaveTime || Now < _waveAt) _waveAt = Now + 0.15;
        _motion.Push(new Vector(_chance.NextDouble() * 6 - 3, 9));
    }

    /// <summary>She is carried about: hair and cloth stay behind. way: how far she was moved, in parts of her own size.</summary>
    public void Swing(Vector way)
    {
        _motion.Push(-new Vector(Math.Clamp(way.X * 90, -14, 14), Math.Clamp(way.Y * 60, -9, 9)));
        (_play, _playUntil) = ("ask", Now + 0.35);
    }

    protected override void OnAttachedToVisualTree(VisualTreeAttachmentEventArgs e)
    {
        base.OnAttachedToVisualTree(e);
        Wardrobe.Changed += InvalidateVisual;
        _top = TopLevel.GetTopLevel(this);
        _top?.AddHandler(PointerMovedEvent, Moved, RoutingStrategies.Tunnel | RoutingStrategies.Bubble, handledEventsToo: true);
        (_shown, _before) = (Look, Look);
        Pace();
    }

    protected override void OnDetachedFromVisualTree(VisualTreeAttachmentEventArgs e)
    {
        base.OnDetachedFromVisualTree(e);
        Wardrobe.Changed -= InvalidateVisual;
        _top?.RemoveHandler(PointerMovedEvent, Moved);
        _top = null;
        _timer.Stop();
    }

    protected override void OnPropertyChanged(AvaloniaPropertyChangedEventArgs change)
    {
        base.OnPropertyChanged(change);
        if (change.Property == LookProperty)
        {
            if (IsCalm || !_timer.IsEnabled) Turn(Look);
            InvalidateVisual();
        }
        if (change.Property == IsCalmProperty || change.Property == IsPaintedProperty || change.Property == StillProperty) Pace();
    }

    private void Moved(object? sender, PointerEventArgs e) => (_pointer, _movedAt) = (e.GetPosition(this), Now);

    private void Pace()
    {
        if (IsCalm || IsPainted || Still is not null || _top is null) _timer.Stop(); else _timer.Start();
        InvalidateVisual();
    }

    private void Turn(string face)
    {
        if (face == _shown) return;
        (_before, _shown, _changedAt) = (_shown, face, Now);
    }

    /// <summary>One small step of her life.</summary>
    private void Live()
    {
        if (!_inView || !IsEffectivelyVisible) return;
        double now = Now, quiet = Look is "off" or "paused" or "gone" ? 1 / 32.0 : 1 / 55.0, passed = now - _last;
        // at rest half as many pictures do; as soon as something moves, all of them
        if (passed < quiet && _motion.IsQuiet && now - _hoppedAt > 1) return;
        _last = now;
        var step = Math.Min(passed, 0.05);

        Turn(now < _playUntil ? _play : Look);

        // where she looks: at the mouse; if that rests for long, here and there by herself
        if (Mouse?.Invoke() is { } screen && _top is not null)
        {
            var at = this.PointToClient(screen);
            if (_pointer is not { } old || (at - old) is var way && Math.Abs(way.X) + Math.Abs(way.Y) > 1) (_pointer, _movedAt) = (at, now);
        }
        if (_shown is "gone") _wanted = default;
        else if (_shown is "thinking") _wanted = new Vector(0.55 + 0.25 * Math.Sin(now * 0.9), -0.75);
        else if (_pointer is { } p && now - _movedAt < 6)
        {
            var eyes = new Point(Bounds.Width / 2, Bounds.Height * (Part == "full" ? 0.17 : 0.45));
            Vector far = p - eyes;
            var reach = Math.Max(90, Math.Min(Bounds.Width, 420) * 0.9);
            _wanted = far / Math.Sqrt(far.SquaredLength + reach * reach);         // never more than 1, and slow near the middle
        }
        else if (now > _glanceUntil)
        {
            _glanceUntil = now + 1.2 + _chance.NextDouble() * 2.6;
            _wanted = _chance.NextDouble() < 0.45 ? default : new Vector(_chance.NextDouble() * 1.4 - 0.7, _chance.NextDouble() * 0.7 - 0.35);
        }

        // When the mouse has rested for long and nothing is going on, she plays a small scene.
        var idle = Look == "off" && !(_pointer is not null && now - _movedAt < 6);
        if (_scene is null && idle && now > _sceneAt) (_scene, _sceneAt) = (Motion.Scenes[_chance.Next(Motion.Scenes.Length)].Beats, now);
        if (_scene is not null && (!idle || now - _sceneAt > _scene.Sum(b => b.Lasts))) (_scene, _sceneAt) = (null, now + 5 + _chance.NextDouble() * 9);
        if (_scene is null) _motion.Look(step, _wanted);
        else
        {
            var into = now - _sceneAt;
            var beat = _scene[^1];
            foreach (var b in _scene) if ((into -= b.Lasts) < 0) { beat = b; break; }
            _motion.Step(step, beat);
            if (beat.Face != "") (_play, _playUntil) = (beat.Face, now + 0.1);
        }
        if (now > _waveAt + Motion.WaveTime) _waveAt = now + 8 + _chance.NextDouble() * 12;
        if (now > _blinkAt + BlinkTime + 0.02) _blinkAt = now + (_chance.NextDouble() < 0.1 ? 0.1 : 2.6 + _chance.NextDouble() * 3.8);
        InvalidateVisual();
    }

    /// <summary>A lid falls quickly, stays shut for a moment and rises more slowly. t: seconds since it began to fall.</summary>
    internal const double BlinkTime = 0.50;

    internal static double Lid(double t)
    {
        if (t is < 0 or > BlinkTime) return 0;
        var part = t < 0.15 ? t / 0.15 : t < 0.22 ? 1 : 1 - (t - 0.22) / (BlinkTime - 0.22);
        part = Math.Clamp(part, 0, 1);
        return part * part * (3 - 2 * part);
    }

    /// <summary>
    /// How much of a look the rest of her follows; the eyes go all the way. The head turns aside only a little (her owner does not want more),
    /// so that she is seen to follow, she tips it towards the mouse and her chest and hips go along. Tips and Sways in radians.
    /// </summary>
    internal const float Turns = 0.35f, Nods = 0.6f, Leans = 0.25f, Tips = 0.075f, Sways = 0.016f;

    private Pose Now_()
    {
        var now = Now;
        var life = _shown switch { "acting" or "speaking" => 1.45f, "listening" or "ask" => 1.15f, "gone" or "paused" => 0.7f, _ => 1f };
        var hop = Motion.Hopping(now - _hoppedAt);
        var open = _shown is "off" or "listening" or "thinking" or "acting" or "ask" or "halted";
        var blink = open && now > _blinkAt ? Lid(now - _blinkAt) : 0;
        var talk = _shown == "speaking" ? Math.Max(0, Math.Sin(now * 11) * 0.6 + Math.Sin(now * 7.3) * 0.5) : 0;
        var tilt = _shown switch { "ask" => 0.075, "thinking" => -0.04, "speaking" => Math.Sin(now * 3.4) * 0.028, "gone" => 0.06, _ => 0 };
        return _motion.Pose(now, life, tilt, hop, blink, talk, now - _waveAt);
    }

    // ---------------------------------------------------------------- drawing
    private static Rect Cut(string part, Outfit o) => part switch
    {
        "full" => new Rect(Controls.Outfit.Whole),
        "face" or "ball" => new Rect(o.FaceAt.X - 128, o.FaceAt.Y - 146, 256, 256),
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
        if (Part == "ball") scale *= 1 - 2 * Rim;
        var size = cut.Size * scale;
        var place = new Rect((Bounds.Width - size.Width) / 2, Part == "full" ? Bounds.Height - size.Height : (Bounds.Height - size.Height) / 2, size.Width, size.Height);
        var moves = _timer.IsEnabled;
        var pose = Still ?? (moves ? Now_() : default);
        double t = moves ? Now : 0, part = moves ? Math.Clamp((Now - _changedAt) / Fade, 0, 1) : 1;
        c.FillRectangle(Brushes.Transparent, new Rect(Bounds.Size));                 // so that all of her can be touched

        if (Part == "bust" && !moves && Still is null && Look == "off" && size.Width <= 128)
        {
            c.Custom(new Thumbnail(place, worn));
            return;
        }
        if (Part == "face")
        {
            c.DrawEllipse(new SolidColorBrush(Accent, 0.16), null, place.Center, size.Width / 2, size.Height / 2);
            using (c.PushGeometryClip(new EllipseGeometry(place))) Puppet(false);
        }
        else if (Part == "ball")
        {
            // One solid circle: nothing half clear, so that it looks the same on every desktop. The louder it is, the wider the light around it.
            var r = size.Width / 2;
            if (Look == "listening")
            {
                var light = r * (1.05 + Math.Clamp(Loud, 0, 4) * 0.028 + 0.015 * Wave(t, 1.6));
                c.DrawEllipse(new SolidColorBrush(Accent, 0.38), null, place.Center, light, light);
            }
            c.DrawEllipse(new SolidColorBrush(Ground), null, place.Center, r, r);
            c.DrawEllipse(new SolidColorBrush(Accent, 0.16), null, place.Center, r, r);
            using (c.PushGeometryClip(new EllipseGeometry(place))) Puppet(false);
            c.DrawEllipse(null, new Pen(new SolidColorBrush(Accent), 2), place.Center, r - 0.5, r - 0.5);
        }
        else if (Part == "full")
        {
            Ground_(c, place, pose);
            Pearls(c, place, pose, front: false);
            Puppet(false);
            Pearls(c, place, pose, front: true);
        }
        else Puppet(true);
        if (Part == "ball" || Part != "full" && size.Width >= 60) Sign(c, place, t);
        else if (Part == "full" && Look == "listening")                              // the only one that also tells how loud it is
            Sign(c, new Rect(place.X + (worn.FaceAt.X - 200) * scale, place.Y + (worn.FaceAt.Y - 188) * scale, 400 * scale, 400 * scale), t);

        void Puppet(bool fades) => c.Custom(IsPainted ? new Painting(place, cut, worn, Look, fades) : new Puppet(place, cut, worn, _before, moves ? _shown : Look, (float)part, pose, fades));
    }

    /// <summary>The shadow at her feet: she stands on something. Away from the light she looks to, and smaller while she is in the air.</summary>
    private void Ground_(DrawingContext c, Rect place, Pose pose)
    {
        var size = 1 - Math.Max(0, pose.Hop) * 4;
        var brush = new RadialGradientBrush { GradientStops = { new GradientStop(new Color(70, Ink.R, Ink.G, Ink.B), 0), new GradientStop(new Color(26, Ink.R, Ink.G, Ink.B), 0.55), new GradientStop(new Color(0, Ink.R, Ink.G, Ink.B), 1) } };
        c.DrawEllipse(brush, null, new Point(place.Center.X - pose.Look.X * place.Width * 0.018, place.Bottom - place.Height * 0.022), place.Width * 0.3 * size, place.Height * 0.021 * size);
    }

    // x and y in parts of the picture, size in parts of its width, and how fast it rises
    private static readonly (double X, double Y, double Size, double Rise)[] Behind =
        [(0.06, 0.62, 0.012, 0.010), (0.13, 0.22, 0.016, 0.013), (0.24, 0.08, 0.009, 0.011), (0.80, 0.10, 0.013, 0.012), (0.93, 0.34, 0.017, 0.009), (0.97, 0.70, 0.010, 0.014)];
    private static readonly (double X, double Y, double Size, double Rise)[] Before =
        [(0.03, 0.40, 0.021, 0.020), (0.16, 0.86, 0.027, 0.017), (0.90, 0.55, 0.024, 0.021), (0.78, 0.93, 0.018, 0.024)];

    /// <summary>Pearls in the air. Those in front move with the look much more than she does, those behind her the other way: that is what depth looks like.</summary>
    private void Pearls(DrawingContext c, Rect place, Pose pose, bool front)
    {
        foreach (var (x, y, size, rise) in front ? Before : Behind)
        {
            var high = (y - pose.Time * rise) % 1;
            if (high < 0) high += 1;
            var seen = Math.Clamp(Math.Min(high, 1 - high) * 8, 0, 1) * (front ? 0.9 : 0.5);       // they come and go softly
            var way = front ? 0.055 : -0.02;
            var at = new Point(place.X + (x + pose.Look.X * way + Wave(pose.Time, 7, x) * 0.012) * place.Width, place.Y + (high + pose.Look.Y * way * 0.5) * place.Height);
            var r = size * place.Width;
            var skin = new RadialGradientBrush
            {
                GradientOrigin = new RelativePoint(0.32, 0.3, RelativeUnit.Relative),
                GradientStops = { new GradientStop(Colors.White, 0), new GradientStop(new Color(255, 0xE3, 0xE1, 0xFD), 0.55), new GradientStop(new Color(255, (byte)((Accent.R + 510) / 3), (byte)((Accent.G + 510) / 3), 255), 1) },
            };
            using (c.PushOpacity(seen)) c.DrawEllipse(skin, null, at, r, r);
        }
    }

    /// <summary>Beside her head, for small sizes: the face alone would be too small to read.</summary>
    private void Sign(DrawingContext c, Rect place, double t)
    {
        IBrush ink = new SolidColorBrush(Ink), ground = new SolidColorBrush(Ground), accent = new SolidColorBrush(Accent);
        var ball = Part == "ball";
        var unit = place.Width / (ball ? 76 : 120);                                  // the smaller she is, the bigger the sign beside her
        using var _ = c.PushTransform(Matrix.CreateScale(unit, unit) * Matrix.CreateTranslation(place.X, place.Y));
        var at = ball ? new Point(65, 65) : Part == "full" ? new Point(110, 44) : new Point(101, 27);
        var line = new Pen(ground, 3, lineCap: PenLineCap.Round, lineJoin: PenLineJoin.Round);
        switch (Look)
        {
            case "listening":
                // Beside her and never behind her: the lower part of the bust is half clear, and whatever is behind it shows through as stripes.
                var halo = 13.2 + Math.Clamp(Loud, 0, 4) * 1.2 + Wave(t, 1.6) * 0.8;
                if (!ball) c.DrawEllipse(new SolidColorBrush(Accent, 0.28), null, at, halo, halo);
                c.DrawEllipse(accent, new Pen(ground, 2), at, 11, 11);
                c.DrawRectangle(Brushes.White, null, new RoundedRect(new Rect(at.X - 2.3, at.Y - 6.6, 4.6, 8.4), 2.3));
                var holder = new StreamGeometry();
                using (var g = holder.Open())
                {
                    g.BeginFigure(at + new Vector(-4.6, -0.6), false);
                    g.CubicBezierTo(at + new Vector(-4.6, 5.4), at + new Vector(4.6, 5.4), at + new Vector(4.6, -0.6));
                    g.EndFigure(false);
                    g.BeginFigure(at + new Vector(0, 4), false);
                    g.LineTo(at + new Vector(0, 6.6));
                    g.EndFigure(false);
                }
                c.DrawGeometry(null, new Pen(Brushes.White, 1.6, lineCap: PenLineCap.Round), holder);
                break;
            case "thinking" when ball:
                Disc();
                for (var i = 0; i < 3; i++) c.DrawEllipse(ground, null, at + new Vector(-5 + i * 5, Wave(t, 1.2, -i * 0.16) * 1.6), 1.7, 1.7);
                break;
            case "thinking":
                for (var i = 0; i < 3; i++) c.DrawEllipse(accent, null, new Point(91 + i * 9, 25 - i * 5 + Wave(t, 1.2, -i * 0.16) * 2), 2 + i, 2 + i);
                break;
            case "acting" when ball:
                Disc();
                Star(c, ground, at, 6.4 + Math.Abs(Wave(t, 1.3)) * 1.8);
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
                if (ball) Disc();
                foreach (var (x, y, s) in ball ? ((double, double, double)[])[(at.X, at.Y, 7)] : [(94, 30, 5), (105, 17, 7)])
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
                    c.DrawGeometry(null, new Pen(ball ? ground : ink, 2.4, lineCap: PenLineCap.Round, lineJoin: PenLineJoin.Round), z);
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
