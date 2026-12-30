using Avalonia;
using Avalonia.Controls;
using Avalonia.Media;

namespace Userdive.App.Controls;

/// <summary>Small ornaments taken from what 澪汐 wears. Kind: shell (with two pearls, as in her hair) or wave (the hem of her dress).</summary>
public sealed class Trim : Control
{
    public static readonly StyledProperty<string> KindProperty = AvaloniaProperty.Register<Trim, string>(nameof(Kind), "shell");
    public static readonly StyledProperty<IBrush?> InkProperty = AvaloniaProperty.Register<Trim, IBrush?>(nameof(Ink));
    public static readonly StyledProperty<IBrush?> GroundProperty = AvaloniaProperty.Register<Trim, IBrush?>(nameof(Ground));

    static Trim() => AffectsRender<Trim>(KindProperty, InkProperty, GroundProperty);

    public string Kind { get => GetValue(KindProperty); set => SetValue(KindProperty, value); }
    public IBrush? Ink { get => GetValue(InkProperty); set => SetValue(InkProperty, value); }
    public IBrush? Ground { get => GetValue(GroundProperty); set => SetValue(GroundProperty, value); }

    public override void Render(DrawingContext c)
    {
        if (Kind == "wave") Wave(c); else Shell(c);
    }

    private void Wave(DrawingContext c)
    {
        const double step = 9;
        double middle = Bounds.Height / 2, high = Bounds.Height * 0.8;
        var line = new StreamGeometry();
        using (var g = line.Open())
        {
            g.BeginFigure(new Point(1, middle), false);
            var up = true;
            for (var x = 1.0; x + step <= Bounds.Width - 1; x += step, up = !up)
                g.QuadraticBezierTo(new Point(x + step / 2, middle + (up ? -high : high)), new Point(x + step, middle));
            g.EndFigure(false);
        }
        c.DrawGeometry(null, new Pen(Ink, 1.3, lineCap: PenLineCap.Round), line);
    }

    private void Shell(DrawingContext c)
    {
        // drawn 24 wide and 20 high: a fan of five ribs over a small foot, and a pearl on each side of the foot
        using var _ = c.PushTransform(Matrix.CreateScale(Bounds.Width / 24, Bounds.Height / 20));
        var foot = new Point(12, 16.5);
        const int ribs = 5;
        Point Rim(double i, double far)
        {
            var angle = Math.PI * (1.08 - 1.16 * i / ribs);
            return foot + new Vector(Math.Cos(angle), -Math.Sin(angle)) * far;
        }
        var fan = new StreamGeometry();
        using (var g = fan.Open())
        {
            g.BeginFigure(foot, true);
            g.LineTo(Rim(0, 9));
            for (var i = 0; i < ribs; i++) g.QuadraticBezierTo(Rim(i + 0.5, 15.5), Rim(i + 1, i == ribs - 1 ? 9 : 11.5));
            g.EndFigure(true);
        }
        c.DrawGeometry(Ground, new Pen(Ink, 1.5, lineJoin: PenLineJoin.Round), fan);
        for (var i = 1; i < ribs; i++) c.DrawLine(new Pen(Ink, 1, lineCap: PenLineCap.Round), foot, Rim(i, 9));
        foreach (var x in (double[])[6.6, 17.4]) c.DrawEllipse(Ground, new Pen(Ink, 1.2), new Point(x, 17.3), 2, 2);
    }
}
