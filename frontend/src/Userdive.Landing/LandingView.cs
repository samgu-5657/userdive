using Avalonia;
using Avalonia.Animation.Easings;
using Avalonia.Controls;
using Avalonia.Interactivity;
using Avalonia.Markup.Xaml;
using Avalonia.Styling;
using Avalonia.Threading;
using Avalonia.VisualTree;
using Userdive.App.Controls;

namespace Userdive.Landing;

/// <summary>Two things side by side, one above the other where there is no room.</summary>
public sealed class Pair : Panel
{
    public static readonly StyledProperty<double> LeftShareProperty = AvaloniaProperty.Register<Pair, double>(nameof(LeftShare), 0.5);
    public static readonly StyledProperty<double> ColumnGapProperty = AvaloniaProperty.Register<Pair, double>(nameof(ColumnGap), 32);
    public const double Narrow = 760;
    private const double RowGap = 20;

    static Pair() => AffectsMeasure<Pair>(LeftShareProperty, ColumnGapProperty);

    public double LeftShare { get => GetValue(LeftShareProperty); set => SetValue(LeftShareProperty, value); }
    public double ColumnGap { get => GetValue(ColumnGapProperty); set => SetValue(ColumnGapProperty, value); }

    protected override Size MeasureOverride(Size available)
    {
        if (Children is not [var a, var b]) return default;
        if (available.Width < Narrow)
        {
            var room = available.WithHeight(double.PositiveInfinity);
            a.Measure(room);
            b.Measure(room);
            return new Size(available.Width, a.DesiredSize.Height + RowGap + b.DesiredSize.Height);
        }
        var left = (available.Width - ColumnGap) * LeftShare;
        a.Measure(new Size(left, double.PositiveInfinity));
        b.Measure(new Size(available.Width - ColumnGap - left, double.PositiveInfinity));
        return new Size(available.Width, Math.Max(a.DesiredSize.Height, b.DesiredSize.Height));
    }

    protected override Size ArrangeOverride(Size final)
    {
        if (Children is not [var a, var b]) return final;
        if (final.Width < Narrow)
        {
            a.Arrange(new Rect(0, 0, final.Width, a.DesiredSize.Height));
            b.Arrange(new Rect(0, a.DesiredSize.Height + RowGap, final.Width, b.DesiredSize.Height));
            return final;
        }
        var left = (final.Width - ColumnGap) * LeftShare;
        a.Arrange(new Rect(0, 0, left, final.Height));
        b.Arrange(new Rect(left + ColumnGap, 0, final.Width - ColumnGap - left, final.Height));
        return final;
    }
}

public partial class LandingView : UserControl
{
    private readonly ScrollViewer _scroll;
    private readonly DispatcherTimer _swim = new() { Interval = TimeSpan.FromMilliseconds(16) };
    private readonly CubicEaseInOut _ease = new();
    private Action _step = () => { };

    public LandingView()
    {
        AvaloniaXamlLoader.Load(this);
        SetValue(Figure.IsPaintedProperty, true);             // also in the window for trying out; the program itself moves her
        _scroll = this.FindControl<ScrollViewer>("Whole")!;
        _swim.Tick += (_, _) => _step();
        AddHandler(PointerWheelChangedEvent, (_, _) => _swim.Stop(), RoutingStrategies.Tunnel);          // the visitor's hand comes first
        var star = this.FindControl<Figure>("Star")!;
        SizeChanged += (_, e) =>
        {
            var narrow = e.NewSize.Width < Pair.Narrow + 60;
            Classes.Set("narrow", narrow);
            var line = this.FindControl<TextBlock>("Headline")!;
            (line.FontSize, line.LineHeight) = narrow ? (54, 62) : (88, 98);
            star.Width = Math.Clamp(e.NewSize.Width - 60, 0, 430);
            star.Height = star.Width * 1.46;          // a tab in the background has no size at first
        };
    }

    private LandingModel? Model => DataContext as LandingModel;

    /// <summary>The next mood is on its way already; she hops into it.</summary>
    private void Touched(object? sender, RoutedEventArgs e) => Dispatcher.UIThread.Post(() => this.FindControl<Figure>("Star")!.Poke(Model?.Mood.Look ?? "speaking"));

    private async void Get(object? sender, RoutedEventArgs e)
    {
        if (Model?.DownloadAddress is { Length: > 0 } address) await Open(address); else Scroll("Files");
    }

    private void Go(object? sender, RoutedEventArgs e)
    {
        if (sender is Button { Tag: string name }) Scroll(name);
    }

    private async void OpenLink(object? sender, RoutedEventArgs e)
    {
        if (sender is Button { Tag: string address }) await Open(address);
    }

    private async Task Open(string address)
    {
        if (TopLevel.GetTopLevel(this) is { } top) await top.Launcher.LaunchUriAsync(new Uri(address));
    }

    private void Turn(object? sender, RoutedEventArgs e)
    {
        if (Model is { } model) model.Demo.Settings.IsNight = !model.Demo.Settings.IsNight;
    }

    /// <summary>One night for the page and the window in it, whichever button is pressed. At first it is the visitor's own.</summary>
    protected override void OnAttachedToVisualTree(VisualTreeAttachmentEventArgs e)
    {
        base.OnAttachedToVisualTree(e);
        if (Model is not { } model || Application.Current is not { } app) return;
        var settings = model.Demo.Settings;
        settings.IsNight = ActualThemeVariant == ThemeVariant.Dark;
        Show(settings.IsNight);
        settings.PropertyChanged += (_, change) =>
        {
            if (change.PropertyName != nameof(settings.IsNight)) return;
            app.RequestedThemeVariant = settings.IsNight ? ThemeVariant.Dark : ThemeVariant.Light;
            Show(settings.IsNight);
        };

        void Show(bool night) => this.FindControl<Icon>("NightIcon")!.Kind = night ? "sun" : "moon";
    }

    /// <summary>The part after the # in the address, as the program links to it: #models. Anything else leaves the page at its top.</summary>
    public void Show(string part)
    {
        if (part is "models") Dispatcher.UIThread.Post(() => Scroll("Models", swim: false), DispatcherPriority.Background);       // once everything has its size
    }

    private void Scroll(string name, bool swim = true)
    {
        if (this.FindControl<Control>(name) is not { } part || part.TranslatePoint(default, _scroll) is not { } at) return;
        var (from, to) = (_scroll.Offset.Y, Math.Clamp(_scroll.Offset.Y + at.Y - 96, 0, Math.Max(0, _scroll.Extent.Height - _scroll.Viewport.Height)));
        _swim.Stop();
        if (!swim || GetValue(Figure.IsCalmProperty))
        {
            _scroll.Offset = new Vector(0, to);
            return;
        }
        var began = DateTime.UtcNow;
        _step = () =>
        {
            var part = Math.Min(1, (DateTime.UtcNow - began).TotalMilliseconds / 650);
            _scroll.Offset = new Vector(0, from + (to - from) * _ease.Ease(part));
            if (part >= 1) _swim.Stop();
        };
        _swim.Start();
    }
}
