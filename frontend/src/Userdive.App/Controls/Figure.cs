using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Interactivity;
using Avalonia.Media;
using Avalonia.Threading;
using Userdive.App.Controls.Avatar;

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
    public static readonly StyledProperty<Pose?> StillProperty = AvaloniaProperty.Register<Figure, Pose?>(nameof(Still));
    public static readonly StyledProperty<Color> InkProperty = AvaloniaProperty.Register<Figure, Color>(nameof(Ink), Color.Parse("#161B33"));
    public static readonly StyledProperty<Color> GroundProperty = AvaloniaProperty.Register<Figure, Color>(nameof(Ground), Color.Parse("#F7F8FC"));
    public static readonly StyledProperty<Color> AccentProperty = AvaloniaProperty.Register<Figure, Color>(nameof(Accent), Color.Parse("#5B4BFF"));

    private const double Fade = 0.22;                // seconds from one face to the next
    private readonly DispatcherTimer _timer = new(DispatcherPriority.Render) { Interval = TimeSpan.FromMilliseconds(16) };
    private readonly Random _chance = new();
    private readonly DateTime _born = DateTime.UtcNow;
    private string _before = "off", _shown = "off";
    private double _changedAt = -10, _last, _blinkAt = 2, _movedAt, _glanceUntil, _hoppedAt = -10, _playUntil;
    private string _play = "";
    private bool _inView = true;
    private Vector _wanted, _look, _speed, _hair, _hairSpeed;
    private Point? _pointer;
    private TopLevel? _top;

    static Figure() => AffectsRender<Figure>(LoudProperty, PartProperty, OutfitProperty, IsCalmProperty, InkProperty, GroundProperty, AccentProperty, StillProperty);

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
        if (IsCalm) return;
        (_play, _playUntil, _hoppedAt) = (face, Now + 1.3, Now);
        _hairSpeed += new Vector(_chance.NextDouble() * 6 - 3, 9);
    }

    /// <summary>She is carried about: hair and cloth stay behind. way: how far she was moved, in parts of her own size.</summary>
    public void Swing(Vector way)
    {
        _hairSpeed -= new Vector(Math.Clamp(way.X * 90, -14, 14), Math.Clamp(way.Y * 60, -9, 9));
        (_play, _playUntil) = ("ask", Now + 0.35);
    }

    protected override void OnAttachedToVisualTree(VisualTreeAttachmentEventArgs e)
    {
        base.OnAttachedToVisualTree(e);
        Wardrobe.Changed += InvalidateVisual;
        AvatarPipeline.Changed += InvalidateVisual;
        AvatarPipeline.FrameReady += Fresh;
        _top = TopLevel.GetTopLevel(this);
        _top?.AddHandler(PointerMovedEvent, Moved, RoutingStrategies.Tunnel | RoutingStrategies.Bubble, handledEventsToo: true);
        (_shown, _before) = (Look, Look);
        Pace();
    }

    protected override void OnDetachedFromVisualTree(VisualTreeAttachmentEventArgs e)
    {
        base.OnDetachedFromVisualTree(e);
        Wardrobe.Changed -= InvalidateVisual;
        AvatarPipeline.Changed -= InvalidateVisual;
        AvatarPipeline.FrameReady -= Fresh;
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
        if (change.Property == IsCalmProperty || change.Property == StillProperty) Pace();
    }

    private void Moved(object? sender, PointerEventArgs e) => (_pointer, _movedAt) = (e.GetPosition(this), Now);

    private void Pace()
    {
        if (IsCalm || Still is not null || _top is null) _timer.Stop(); else _timer.Start();
        InvalidateVisual();
    }

    /// <summary>A picture of the 3D figure is ready. Whoever moves asks for it in any case; one who stands still has to be told, and once is enough.</summary>
    private void Fresh()
    {
        if (_told) return;
        _told = true;
        Dispatcher.UIThread.Post(() =>
        {
            _told = false;
            if (!_timer.IsEnabled || !_seen3D) InvalidateVisual();
        }, DispatcherPriority.Render);
    }

    private volatile bool _told;
    private bool _seen3D;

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
        if (passed < quiet && (_speed + _hairSpeed).Length < 0.6 && now - _hoppedAt > 1) return;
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

        // springs: the look arrives with a little too much; the hair follows later and swings on
        for (var left = step; left > 0; left -= 0.008)
        {
            var d = Math.Min(left, 0.008);
            _speed += ((_wanted - _look) * 90 - _speed * 15) * d;
            _look += _speed * d;
            _hairSpeed += (-_speed * 9 - _hair * 60 - _hairSpeed * 4.6) * d;
            _hair += _hairSpeed * d;
        }
        if (now > _blinkAt + 0.2) _blinkAt = now + (_chance.NextDouble() < 0.18 ? 0.12 : 1.8 + _chance.NextDouble() * 3.6);
        InvalidateVisual();
    }

    private Pose Now_()
    {
        var now = Now;
        var life = _shown switch { "acting" or "speaking" => 1.45f, "listening" or "ask" => 1.15f, "gone" or "paused" => 0.7f, _ => 1f };
        var hop = 0.0;
        if (now - _hoppedAt is >= 0 and < 0.75 and var h)
            hop = h < 0.1 ? -0.025 * Math.Sin(h / 0.1 * Math.PI) : h < 0.45 ? 0.028 * Math.Sin((h - 0.1) / 0.35 * Math.PI) : -0.018 * Math.Sin((h - 0.45) / 0.3 * Math.PI) * (1 - (h - 0.45) / 0.3);
        var open = _shown is "off" or "listening" or "thinking" or "acting" or "ask" or "halted";
        var blink = open && now > _blinkAt ? Math.Clamp(1.6 - Math.Abs((now - _blinkAt) / 0.085 - 1.1) * 1.5, 0, 1) : 0;
        var talk = _shown == "speaking" ? Math.Max(0, Math.Sin(now * 11) * 0.6 + Math.Sin(now * 7.3) * 0.5) : 0;
        var tilt = _shown switch { "ask" => 0.075, "thinking" => -0.04, "speaking" => Math.Sin(now * 3.4) * 0.028, "gone" => 0.06, _ => 0 };
        return new Pose((float)now, life, new((float)_look.X, (float)_look.Y), new((float)Math.Clamp(_hair.X, -1.4, 1.4), (float)Math.Clamp(_hair.Y, -1.4, 1.4)),
                        (float)tilt, (float)hop, (float)blink, (float)Math.Min(1, talk));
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
        var moves = _timer.IsEnabled;
        var pose = Still ?? (moves ? Now_() : default);
        double t = moves ? Now : 0, part = moves ? Math.Clamp((Now - _changedAt) / Fade, 0, 1) : 1;
        c.FillRectangle(Brushes.Transparent, new Rect(Bounds.Size));                 // so that all of her can be touched

        if (Part == "face")
        {
            c.DrawEllipse(new SolidColorBrush(Accent, 0.16), null, place.Center, size.Width / 2, size.Height / 2);
            using (c.PushGeometryClip(new EllipseGeometry(place))) Puppet(false);
        }
        else
        {
            if (_shown == "listening") Sound(c, place, t);
            Puppet(Part != "full");
        }
        if (Part != "full" && size.Width >= 60) Sign(c, place, t);

        void Puppet(bool fades)
        {
            if (AvatarPipeline.Use3D)
            {
                var scalePx = TopLevel.GetTopLevel(this)?.RenderScaling ?? 1.0;
                var pxW = Math.Clamp((int)Math.Round(size.Width * scalePx), 32, 1024);
                var pxH = Math.Clamp((int)Math.Round(size.Height * scalePx), 32, 1024);
                var isNight = Ground.R + Ground.G + Ground.B < 256;
                var req = AvatarPipeline.BuildRequest(Part, Outfit, moves ? _shown : Look, pose, pxW, pxH, Loud, isNight, this);
                if (_seen3D = AvatarPipeline.TryRender3D(req, out var frame))
                {
                    c.Custom(new Avatar3DDrawOp(place, frame, fades));
                    return;
                }
                if (AvatarPipeline.IsComing(req)) return;
            }
            c.Custom(new Puppet(place, cut, worn, _before, moves ? _shown : Look, (float)part, pose, fades));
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
