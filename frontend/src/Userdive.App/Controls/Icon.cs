using Avalonia;
using Avalonia.Controls.Documents;
using Avalonia.Controls;
using Avalonia.Media;

namespace Userdive.App.Controls;

/// <summary>Line icons on a 24 by 24 grid, drawn for this program. The colour is that of the text around them.</summary>
public sealed class Icon : Control
{
    public static readonly StyledProperty<string> KindProperty = AvaloniaProperty.Register<Icon, string>(nameof(Kind), "");
    public static readonly StyledProperty<double> SizeProperty = AvaloniaProperty.Register<Icon, double>(nameof(Size), 20);

    private static readonly Dictionary<string, string> Lines = new()
    {
        ["mic"] = "M12,3 A3.2,3.2 0 0 1 15.2,6.2 V11 A3.2,3.2 0 0 1 8.8,11 V6.2 A3.2,3.2 0 0 1 12,3 Z M5.5,11 A6.5,6.5 0 0 0 18.5,11 M12,17.5 V21 M8.5,21 H15.5",
        ["mic-off"] = "M8.8,8.8 V11 A3.2,3.2 0 0 0 14,13.5 M15.2,10 V6.2 A3.2,3.2 0 0 0 9,5.2 M5.5,11 A6.5,6.5 0 0 0 16.4,15.8 M18.4,12 A6.5,6.5 0 0 0 18.5,11 M12,17.5 V21 M8.5,21 H15.5 M4,3.5 L20,19.5",
        ["keys"] = "M5,6 H19 A2,2 0 0 1 21,8 V16 A2,2 0 0 1 19,18 H5 A2,2 0 0 1 3,16 V8 A2,2 0 0 1 5,6 Z M7,10 H7.01 M10.3,10 H10.31 M13.7,10 H13.71 M17,10 H17.01 M8,14 H16",
        ["eye"] = "M2.5,12 C5,7.2 8.2,5.5 12,5.5 C15.8,5.5 19,7.2 21.5,12 C19,16.8 15.8,18.5 12,18.5 C8.2,18.5 5,16.8 2.5,12 Z M12,9 A3,3 0 1 1 11.99,9 Z",
        ["send"] = "M12,20 V5 M5.5,11.5 L12,5 L18.5,11.5",
        ["pause"] = "M8.5,5.5 V18.5 M15.5,5.5 V18.5",
        ["play"] = "M8,5.2 L18.5,12 L8,18.8 Z",
        ["stop"] = "M8,6.5 H16 A1.5,1.5 0 0 1 17.5,8 V16 A1.5,1.5 0 0 1 16,17.5 H8 A1.5,1.5 0 0 1 6.5,16 V8 A1.5,1.5 0 0 1 8,6.5 Z",
        ["home"] = "M3.5,11.5 L12,4 L20.5,11.5 M6,9.8 V19.5 H18 V9.8 M10,19.5 V14.5 H14 V19.5",
        ["chat"] = "M5.5,4.5 H18.5 A2.5,2.5 0 0 1 21,7 V14 A2.5,2.5 0 0 1 18.5,16.5 H11 L6.5,20.5 V16.5 H5.5 A2.5,2.5 0 0 1 3,14 V7 A2.5,2.5 0 0 1 5.5,4.5 Z",
        ["cube"] = "M12,3 L20,7.5 V16.5 L12,21 L4,16.5 V7.5 Z M4,7.5 L12,12 L20,7.5 M12,12 V21",
        ["heart"] = "M12,20 C5,15.5 3,12 3,8.8 C3,6 5.1,4 7.6,4 C9.5,4 11.2,5.1 12,6.8 C12.8,5.1 14.5,4 16.4,4 C18.9,4 21,6 21,8.8 C21,12 19,15.5 12,20 Z",
        ["sliders"] = "M4,7 H13 M17.5,7 H20 M15.2,4.8 A2.2,2.2 0 1 1 15.19,4.8 Z M4,17 H6.5 M11,17 H20 M8.8,14.8 A2.2,2.2 0 1 1 8.79,14.8 Z",
        ["compass"] = "M12,3 A9,9 0 1 1 11.99,3 Z M15.8,8.2 L13.7,13.7 L8.2,15.8 L10.3,10.3 Z",
        ["moon"] = "M20,14.2 A8.3,8.3 0 1 1 9.8,4 A6.6,6.6 0 0 0 20,14.2 Z",
        ["sun"] = "M12,8 A4,4 0 1 1 11.99,8 Z M12,2.5 V4.5 M12,19.5 V21.5 M2.5,12 H4.5 M19.5,12 H21.5 M5.3,5.3 L6.7,6.7 M17.3,17.3 L18.7,18.7 M5.3,18.7 L6.7,17.3 M17.3,6.7 L18.7,5.3",
        ["folder"] = "M3.5,7 A2,2 0 0 1 5.5,5 H9.5 L11.5,7.5 H18.5 A2,2 0 0 1 20.5,9.5 V17 A2,2 0 0 1 18.5,19 H5.5 A2,2 0 0 1 3.5,17 Z",
        ["refresh"] = "M20,5 V10 H15 M4,19 V14 H9 M19.2,10 A7.8,7.8 0 0 0 5.6,7.6 M4.8,14 A7.8,7.8 0 0 0 18.4,16.4",
        ["trash"] = "M4.5,7 H19.5 M9.5,7 V4.5 H14.5 V7 M6.5,7 L7.3,19.5 H16.7 L17.5,7 M10.3,11 V15.5 M13.7,11 V15.5",
        ["check"] = "M5,12.5 L10,17.5 L19.5,7",
        ["cross"] = "M6,6 L18,18 M18,6 L6,18",
        ["alert"] = "M12,6 V13.5 M12,17.8 V17.81",
        ["sound"] = "M4,9.5 V14.5 H7.5 L12,18.5 V5.5 L7.5,9.5 Z M15.5,9 A4.2,4.2 0 0 1 15.5,15 M18,6.3 A8,8 0 0 1 18,17.7",
        ["sound-off"] = "M4,9.5 V14.5 H7.5 L12,18.5 V5.5 L7.5,9.5 Z M15.8,9.6 L20.6,14.4 M20.6,9.6 L15.8,14.4",
        ["chat-off"] = "M8.5,4.5 H18.5 A2.5,2.5 0 0 1 21,7 V14 A2.5,2.5 0 0 1 19.6,16.2 M15.5,16.5 H11 L6.5,20.5 V16.5 H5.5 A2.5,2.5 0 0 1 3,14 V7 A2.5,2.5 0 0 1 4,5 M4,3.5 L20,19.5",
        ["pin"] = "M9,3.5 H15 M10,3.5 V9 L6.5,13.5 H17.5 L14,9 V3.5 M12,13.5 V20.5",
        ["pin-off"] = "M9,3.5 H15 M10,6.5 V3.5 M10,9.5 L6.5,13.5 H13.8 M14,3.5 V9 L16.6,12.4 M12,13.5 V20.5 M4,3.5 L20,19.5",
        ["again"] = "M4.5,5 V10 H9.5 M5.2,10 A7.6,7.6 0 1 1 4.6,14",
        ["ghost"] = "M12,4 A7,7 0 0 1 19,11 V19.5 L16.7,17.8 L14.3,19.5 L12,17.8 L9.7,19.5 L7.3,17.8 L5,19.5 V11 A7,7 0 0 1 12,4 Z M9.5,10.5 V11.5 M14.5,10.5 V11.5",
        ["power"] = "M12,3.5 V11 M7,6.8 A7.5,7.5 0 1 0 17,6.8",
        ["link"] = "M9,6 H6.5 A2,2 0 0 0 4.5,8 V17.5 A2,2 0 0 0 6.5,19.5 H16 A2,2 0 0 0 18,17.5 V15 M12.5,4.5 H19.5 V11.5 M19,5 L11,13",
        ["down"] = "M12,4 V15.5 M6.5,10.5 L12,16 L17.5,10.5 M5,20 H19",
        ["shield"] = "M12,3 L19.5,6 V11.5 C19.5,16 16.5,19.3 12,21 C7.5,19.3 4.5,16 4.5,11.5 V6 Z M8.8,12 L11.2,14.4 L15.4,9.8",
        ["hand"] = "M7.5,12.5 V6.8 A1.4,1.4 0 0 1 10.3,6.8 V11 M10.3,11 V5 A1.4,1.4 0 0 1 13.1,5 V11 M13.1,11 V6 A1.4,1.4 0 0 1 15.9,6 V12 M15.9,9.5 A1.4,1.4 0 0 1 18.7,9.5 V14 A6.5,6.5 0 0 1 12.2,20.5 C9,20.5 7.6,18.8 6.3,16.4 L4.4,13 A1.4,1.4 0 0 1 6.8,11.5 L7.5,12.5",
        ["spark"] = "M12,3 Q12.6,11.4 21,12 Q12.6,12.6 12,21 Q11.4,12.6 3,12 Q11.4,11.4 12,3 Z",
        ["next"] = "M9,5.5 L15.5,12 L9,18.5",
    };

    private static readonly Dictionary<string, Geometry> Read = [];

    static Icon()
    {
        AffectsRender<Icon>(KindProperty, SizeProperty, TextElement.ForegroundProperty);
        AffectsMeasure<Icon>(SizeProperty);
    }

    public string Kind { get => GetValue(KindProperty); set => SetValue(KindProperty, value); }
    public double Size { get => GetValue(SizeProperty); set => SetValue(SizeProperty, value); }
    public static IReadOnlyCollection<string> Kinds => Lines.Keys;

    protected override Size MeasureOverride(Size available) => new(Size, Size);

    public override void Render(DrawingContext c)
    {
        if (!Lines.TryGetValue(Kind ?? "", out var line)) return;
        if (!Read.TryGetValue(Kind!, out var shape)) shape = Read[Kind!] = Geometry.Parse(line);
        var pen = new Pen(GetValue(TextElement.ForegroundProperty), 1.9, lineCap: PenLineCap.Round, lineJoin: PenLineJoin.Round);
        var scale = Size / 24;
        using (c.PushTransform(Matrix.CreateScale(scale, scale) * Matrix.CreateTranslation((Bounds.Width - Size) / 2, (Bounds.Height - Size) / 2)))
            c.DrawGeometry(null, pen, shape);
    }
}
