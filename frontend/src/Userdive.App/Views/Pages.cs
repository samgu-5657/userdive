using System.Collections.Specialized;
using Avalonia;
using Avalonia.Animation;
using Avalonia.Animation.Easings;
using Avalonia.Controls;
using Avalonia.Controls.Primitives;
using Avalonia.Input;
using Avalonia.Interactivity;
using Avalonia.Markup.Xaml;
using Avalonia.Media.Transformation;
using Avalonia.Platform.Storage;
using Avalonia.Threading;
using Avalonia.VisualTree;
using Userdive.App.Controls;
using Userdive.App.Models;
using Page = Userdive.App.Models.Page;

namespace Userdive.App.Views;

/// <summary>The whole inside of the main window; the web page shows the same one.</summary>
public partial class MainView : UserControl
{
    private readonly Dictionary<Page, Control> _pages = [];
    private readonly TransitioningContentControl _shown;
    private readonly Button _me;
    private readonly Border _way;
    private readonly Control _fold;              // the small arrow beside her picture
    private IDisposable? _later;
    private bool _held;                          // opened by a click: it stays until the next one, wherever the mouse goes

    private async void OpenLink(object? sender, RoutedEventArgs e) => await Web.Open(sender);

    public MainView()
    {
        AvaloniaXamlLoader.Load(this);
        _me = this.FindControl<Button>("Me")!;
        _way = this.FindControl<Border>("Way")!;
        _fold = this.FindControl<Control>("Fold")!;
        foreach (var part in (Control[])[_me, _way])
        {
            part.PointerEntered += (_, e) => { if (e.Pointer.Type == PointerType.Mouse) Unfold(true); };
            part.PointerExited += (_, _) => { if (!_held) Unfold(false, 280); };              // a moment to get from one to the other
        }
        _me.Click += (_, _) => { _held = !_held; Unfold(_held); };
        _way.AddHandler(Button.ClickEvent, (_, e) =>
        {
            if (e.Source is ToggleButton) return;                                          // day and night: one may want to look
            _held = false;
            Unfold(false, 120);
        });
        AddHandler(PointerPressedEvent, (_, e) =>
        {
            if (!_held || e.Source is Visual at && (_way.IsVisualAncestorOf(at) || _me.IsVisualAncestorOf(at) || at == _way || at == _me)) return;
            _held = false;
            Unfold(false);
        }, RoutingStrategies.Tunnel);
        KeyDown += (_, e) => { if (e.Key == Key.Escape && _way.IsVisible) { _held = false; Unfold(false); } };
        _shown = this.FindControl<TransitioningContentControl>("Pages")!;
        DataContextChanged += (_, _) =>
        {
            if (DataContext is not DeskModel desk) return;
            desk.PropertyChanged += (_, e) => { if (e.PropertyName == nameof(DeskModel.Page)) Show(desk.Page); };
            desk.Settings.PropertyChanged += (_, e) => { if (e.PropertyName == nameof(SettingsModel.IsCalm)) Calm(desk.Settings.IsCalm); };
            Calm(desk.Settings.IsCalm);
            Show(desk.Page);
        };
    }

    public bool IsWayOpen => _way.IsVisible && _way.Opacity > 0;

    /// <summary>Lets the way around come out from under her picture, or go back, perhaps after a moment.</summary>
    private void Unfold(bool open, int after = 0)
    {
        _later?.Dispose();
        _later = null;
        if (after > 0) _later = DispatcherTimer.RunOnce(() => Unfold(open), TimeSpan.FromMilliseconds(after));
        else if (open)
        {
            _way.IsVisible = true;
            (_way.Opacity, _way.RenderTransform) = (1, TransformOperations.Parse("translateY(0px)"));
            _fold.RenderTransform = TransformOperations.Parse("rotate(180deg)");
        }
        else
        {
            (_way.Opacity, _way.RenderTransform) = (0, TransformOperations.Parse("translateY(-10px)"));
            _fold.RenderTransform = TransformOperations.Parse("rotate(0deg)");
            _later = DispatcherTimer.RunOnce(() => _way.IsVisible = false, TimeSpan.FromMilliseconds(170));
        }
    }

    /// <summary>Room for the buttons of the window at the right end of the bar, or at the left end of the page.</summary>
    public void LeaveRoom(double right, double top = 0)
    {
        this.FindControl<DockPanel>("Bar")!.Margin = new Thickness(150, 14, 18 + right, 0);
        if (top > 0) Padding = new Thickness(0, top, 0, 0);
    }

    private void Show(Page page)
    {
        if (!_pages.TryGetValue(page, out var view))
            _pages[page] = view = page switch
            {
                Page.Models => new ModelsPage(), Page.Memory => new MemoryPage(), Page.Settings => new SettingsPage(), Page.Guide => new GuidePage(),
                _ => new HomePage(),
            };
        _shown.Content = view;
    }

    private void Calm(bool calm)
    {
        SetValue(Figure.IsCalmProperty, calm);
        _shown.PageTransition = calm ? null : new CompositePageTransition
        {
            PageTransitions =
            {
                new CrossFade(TimeSpan.FromMilliseconds(180)),
                new PageSlide(TimeSpan.FromMilliseconds(320), PageSlide.SlideAxis.Vertical) { SlideInEasing = new CubicEaseOut(), SlideOutEasing = new CubicEaseIn() },
            },
        };
    }
}

public partial class HomePage : UserControl
{
    private readonly ScrollViewer _scroll;
    private DeskModel? _desk;
    private IDisposable? _hush;
    private int _line;

    public HomePage()
    {
        AvaloniaXamlLoader.Load(this);
        _scroll = this.FindControl<ScrollViewer>("Scroll")!;
        this.FindControl<Figure>("Big")!.PointerPressed += Touched;
        DataContextChanged += (_, _) =>
        {
            if (_desk is not null)
            {
                _desk.Talk.CollectionChanged -= Down;
                _desk.WindowAsked -= Asked;
            }
            _desk = DataContext as DeskModel;
            if (_desk is null) return;
            _desk.Talk.CollectionChanged += Down;
            _desk.WindowAsked += Asked;
        };
    }

    private static readonly string[] Lines =
        ["嗯？我在呢。", "有什么要我做的吗？", "头发要被你弄乱啦。", "今天也辛苦了。", "别戳啦，会痒。", "你说，我听着呢。"];

    /// <summary>Touched, she hops and says something. It is only play: nothing is sent to the back end.</summary>
    private void Touched(object? sender, PointerPressedEventArgs e)
    {
        var big = this.FindControl<Figure>("Big")!;
        if (big.IsCalm) return;
        var says = this.FindControl<Border>("Says")!;
        this.FindControl<TextBlock>("Line")!.Text = Lines[_line];
        big.Poke(_line is 2 or 4 ? "halted" : _line == 1 ? "ask" : "speaking");
        _line = (_line + 1) % Lines.Length;
        says.Opacity = 1;
        _hush?.Dispose();
        _hush = DispatcherTimer.RunOnce(() => says.Opacity = 0, TimeSpan.FromSeconds(2.4));
    }

    /// <summary>She stands at the right; what is said keeps to the left of her. In a narrow window she takes less room.</summary>
    protected override void OnSizeChanged(SizeChangedEventArgs e)
    {
        base.OnSizeChanged(e);
        var room = Math.Clamp(e.NewSize.Width * 0.43, 240, 520);
        this.FindControl<Figure>("Big")!.Width = room;
        this.FindControl<Panel>("Left")!.Margin = new Thickness(0, 0, room - 60, 0);
        this.FindControl<Border>("Says")!.Margin = new Thickness(0, 10, room * 0.66, 0);
    }

    private void Asked(string what)
    {
        if (what != "type") return;
        var entry = this.FindControl<TextBox>("Entry")!;
        entry.Focus();
        entry.CaretIndex = entry.Text?.Length ?? 0;
    }

    private void Down(object? sender, NotifyCollectionChangedEventArgs e) => Dispatcher.UIThread.Post(_scroll.ScrollToEnd, DispatcherPriority.Background);
}

/// <summary>Links out of the program: opened in the user's own browser, and only when they press a button.</summary>
internal static class Web
{
    internal static async Task Open(object? sender)
    {
        if (sender is Button { Tag: string link } button && Uri.TryCreate(link, UriKind.Absolute, out var address) && address.Scheme == "https"
            && TopLevel.GetTopLevel(button) is { } top)
            await top.Launcher.LaunchUriAsync(address);
    }
}

public partial class ModelsPage : UserControl
{
    public ModelsPage() => AvaloniaXamlLoader.Load(this);

    private async void OpenLink(object? sender, RoutedEventArgs e) => await Web.Open(sender);

    private async void Pick(object? sender, RoutedEventArgs e)
    {
        if (TopLevel.GetTopLevel(this) is not { StorageProvider.CanOpen: true } top || DataContext is not DeskModel desk) return;
        var files = await top.StorageProvider.OpenFilePickerAsync(new FilePickerOpenOptions
        {
            Title = "选一个模型文件", FileTypeFilter = [new FilePickerFileType("模型文件") { Patterns = ["*.gguf"] }],
        });
        if (files.FirstOrDefault()?.TryGetLocalPath() is { } path) desk.UseFile(path);
    }
}

public partial class MemoryPage : UserControl
{
    public MemoryPage() => AvaloniaXamlLoader.Load(this);

    private void ForgetAll(object? sender, RoutedEventArgs e)
    {
        this.FindControl<Button>("All")!.Flyout!.Hide();
        (DataContext as DeskModel)?.DoCommand.Execute("forget_all");
    }
}

public partial class SettingsPage : UserControl
{
    public SettingsPage() => AvaloniaXamlLoader.Load(this);

    private async void Browse(object? sender, RoutedEventArgs e)
    {
        if (TopLevel.GetTopLevel(this) is not { StorageProvider.CanPickFolder: true } top || DataContext is not DeskModel desk) return;
        var folders = await top.StorageProvider.OpenFolderPickerAsync(new FolderPickerOpenOptions { Title = "选一个文件夹" });
        if (folders.FirstOrDefault()?.TryGetLocalPath() is not { } path || sender is not Button { Tag: string name }) return;
        if (name == "notes_folder") desk.Settings.NotesFolder = path; else desk.Settings.ServerFolder = path;
        desk.Settings.SaveCommand.Execute(name);
    }
}

public partial class GuidePage : UserControl
{
    public GuidePage() => AvaloniaXamlLoader.Load(this);

    /// <summary>A step that is done hides its files; this shows and hides them again.</summary>
    private void LookAgain(object? sender, RoutedEventArgs e)
    {
        if (sender is Button { Parent: Panel step } && step.Children.OfType<ItemsControl>().FirstOrDefault() is { } files)
            files.SetCurrentValue(IsVisibleProperty, !files.IsVisible);
    }

    private async void OpenLink(object? sender, RoutedEventArgs e) => await Web.Open(sender);
}
