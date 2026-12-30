using System.ComponentModel;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Chrome;
using Avalonia.Input;
using Avalonia.Media;
using Avalonia.Platform;
using Avalonia.Platform.Storage;
using Avalonia.Threading;
using Userdive.App.Models;
using Userdive.App.Views;

namespace Userdive.Desktop;

public sealed class MainWindow : Window
{
    public const string TitleText = "澪汐";

    public MainWindow(DeskModel desk)
    {
        Title = TitleText;
        (Width, Height, MinWidth, MinHeight) = (1080, 720, 860, 600);
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        DataContext = desk;
        var view = new MainView();
        Content = view;
        if (OperatingSystem.IsWindows() || OperatingSystem.IsMacOS())
        {
            ExtendClientAreaToDecorationsHint = true;
            ExtendClientAreaTitleBarHeightHint = 44;
            WindowDrawnDecorations.SetTitleBarDecorations(this, TitleBarDecorations.All & ~TitleBarDecorations.Title & ~TitleBarDecorations.FullScreenButton);
            if (OperatingSystem.IsMacOS()) view.LeaveRoom(0, top: 24); else view.LeaveRoom(150);
        }
        Opened += (_, _) => { if (OperatingSystem.IsWindows()) Win.ShowIcon(Win.Handle(this)); };
        desk.WindowAsked += what =>
        {
            if (what == "small") WindowState = WindowState.Minimized;
            if (what == "show") Come();
        };
        desk.FolderAsked += async path => await Launcher.LaunchDirectoryInfoAsync(new DirectoryInfo(path));
    }

    private void Come()
    {
        if (WindowState == WindowState.Minimized) WindowState = WindowState.Normal;
        Activate();
        if (OperatingSystem.IsWindows()) Win.ToFront(Win.Handle(this));
    }
}

/// <summary>A window without a frame that never takes the keyboard. It is above all others as long as the user wants it to be.</summary>
public abstract class AsideWindow : Window
{
    protected AsideWindow(DeskModel desk)
    {
        WindowDecorations = WindowDecorations.None;
        Background = Brushes.Transparent;
        TransparencyLevelHint = [WindowTransparencyLevel.Transparent];
        (Topmost, ShowInTaskbar, ShowActivated, CanResize, Focusable) = (desk.Settings.IsOnTop, false, false, false, false);
        void Pin(object? sender, PropertyChangedEventArgs e)
        {
            if (e.PropertyName == nameof(SettingsModel.IsOnTop)) Topmost = desk.Settings.IsOnTop;
        }
        desk.Settings.PropertyChanged += Pin;
        Closed += (_, _) => desk.Settings.PropertyChanged -= Pin;
        WindowStartupLocation = WindowStartupLocation.Manual;
        Opened += (_, _) =>
        {
            if (!OperatingSystem.IsWindows()) return;
            var handle = Win.Handle(this);
            Win.StayAside(handle);
            Win.HideFromPictures(handle);
            Settle(handle);
        };
    }

    protected virtual void Settle(nint handle) { }

    protected Screen? Where => Screens.ScreenFromPoint(Position) ?? Screens.Primary;
}

public sealed class BallWindow : AsideWindow
{
    private const int ToDrag = 6;                // pixels before a press becomes moving it
    private readonly DeskModel _desk;
    private readonly BallView _view = new();
    private (PixelPoint Pointer, PixelPoint Window)? _press;
    private bool _dragged;

    public BallWindow(DeskModel desk) : base(desk)
    {
        _desk = desk;
        Title = "悬浮的澪汐";
        DataContext = desk;
        Content = _view;
        Fit();
        CarriedBy(_view.Body, _view.Press);
        _desk.PropertyChanged += Changed;
        Closed += (_, _) => _desk.PropertyChanged -= Changed;
        Opened += (_, _) => Place();
    }

    /// <summary>Her picture without the buttons, in pixels of the screen.</summary>
    public PixelRect Her
    {
        get
        {
            var buttons = (int)(BallView.ExtrasWidth * RenderScaling);
            var side = (int)(Height * RenderScaling);
            return new PixelRect(Position.X + (_view.ButtonsLeft ? buttons : 0), Position.Y, side, side);
        }
    }

    public Screen? Around => Where;

    /// <summary>Dragging this moves her; pressed: what a press without dragging means.</summary>
    public void CarriedBy(Control handle, Action? pressed = null)
    {
        PixelPoint Pointer(PointerEventArgs e) => handle.PointToScreen(e.GetPosition(handle));
        handle.PointerPressed += (_, e) =>
        {
            if (!e.GetCurrentPoint(handle).Properties.IsLeftButtonPressed) return;
            (_press, _dragged) = ((Pointer(e), Position), false);
            e.Pointer.Capture(handle);
        };
        handle.PointerMoved += (_, e) =>
        {
            if (_press is not { } press) return;
            var way = Pointer(e) - press.Pointer;
            _dragged |= Math.Max(Math.Abs(way.X), Math.Abs(way.Y)) >= ToDrag;
            if (!_dragged) return;
            var to = press.Window + way;
            _view.Swing(new Vector(to.X - Position.X, to.Y - Position.Y));
            Position = to;
        };
        handle.PointerReleased += (_, e) =>
        {
            if (_press is null) return;
            (_press, var dragged) = (null, _dragged);
            e.Pointer.Capture(null);
            if (!dragged)
            {
                pressed?.Invoke();
                return;
            }
            KeepOnScreen();
            ChooseSide();
            _desk.MoveBall(Position.X, Position.Y);
        };
    }

    protected override void Settle(nint handle)
    {
        if (OperatingSystem.IsWindows()) Win.LetThrough(handle, _desk.BallLetsThrough);
    }

    private void Changed(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(DeskModel.BallSize)) Fit();
        if (e.PropertyName == nameof(DeskModel.BallLetsThrough) && OperatingSystem.IsWindows() && Win.Handle(this) is not 0 and var handle)
            Win.LetThrough(handle, _desk.BallLetsThrough);
    }

    private void Fit()
    {
        var side = _desk.BallSize * 1.2;         // the setting is the size of the circle; around it is room for the light and the sign
        (Width, Height) = (side + BallView.ExtrasWidth, side);
    }

    private void Place()
    {
        var area = Where?.WorkingArea ?? new PixelRect(0, 0, 1280, 720);
        Position = _desk.BallAt is [var x, var y] ? new PixelPoint(x, y)
            : new PixelPoint(area.Right - (int)(Width * RenderScaling) - 30, area.Y + area.Height * 2 / 3);
        KeepOnScreen();
        _view.ButtonsLeft = !IsOnTheRight();
    }

    private void KeepOnScreen()
    {
        if (Where is not { } screen) return;
        var (area, size) = (screen.WorkingArea, PixelSize.FromSize(new Size(Width, Height), RenderScaling));
        Position = new PixelPoint(Math.Clamp(Position.X, area.X, Math.Max(area.X, area.Right - size.Width)),
                                  Math.Clamp(Position.Y, area.Y, Math.Max(area.Y, area.Bottom - size.Height)));
    }

    private bool IsOnTheRight() => Where is { } s && Position.X + Width * RenderScaling / 2 > s.Bounds.X + s.Bounds.Width / 2.0;

    /// <summary>澪汐 stays where she was put down; only the buttons change sides.</summary>
    private void ChooseSide()
    {
        var left = !IsOnTheRight();
        if (left == _view.ButtonsLeft) return;
        _view.ButtonsLeft = left;
        Position += new PixelVector((int)(BallView.ExtrasWidth * RenderScaling) * (left ? -1 : 1), 0);
        KeepOnScreen();
    }
}

/// <summary>What was heard and what she does, beside her. It goes where she goes, and dragging it carries her along.</summary>
public sealed class BubbleWindow : AsideWindow
{
    private readonly DeskModel _desk;
    private readonly BallWindow _ball;
    private readonly BubbleView _view = new();
    private readonly DispatcherTimer _hush = new();
    private bool _quiet;

    public BubbleWindow(DeskModel desk, BallWindow ball) : base(desk)
    {
        (_desk, _ball) = (desk, ball);
        Title = "澪汐在说什么";
        DataContext = desk;
        Content = _view;
        SizeToContent = SizeToContent.WidthAndHeight;
        _hush.Tick += (_, _) => { if (!_view.IsPointerOver) Quiet(true); };
        _ball.CarriedBy(_view);
        _ball.PositionChanged += Moved;
        _ball.SizeChanged += Grown;
        SizeChanged += Grown;
        _desk.PropertyChanged += Changed;
        Opened += (_, _) => { Follow(); Speak(); };
        Closed += (_, _) =>
        {
            _hush.Stop();
            _ball.PositionChanged -= Moved;
            _ball.SizeChanged -= Grown;
            _desk.PropertyChanged -= Changed;
        };
    }

    // Like her: while the assistant works with the mouse, clicks go to what is below. So they do when there is nothing to see here.
    protected override void Settle(nint handle)
    {
        if (OperatingSystem.IsWindows()) Win.LetThrough(handle, _desk.BallLetsThrough || _quiet);
    }

    private void Changed(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(DeskModel.BallLetsThrough)) SettleAgain();
        if (e.PropertyName is nameof(DeskModel.StripText) or nameof(DeskModel.StripBadge) or nameof(DeskModel.StripLook)) Speak();
    }

    private void Speak()
    {
        _hush.Stop();
        var stays = BubbleView.Stays(_desk.StripLook, _desk.StripText);
        Quiet(stays == TimeSpan.Zero);
        if (stays is not { Ticks: > 0 } time) return;
        _hush.Interval = time;
        _hush.Start();
    }

    private void Quiet(bool quiet)
    {
        if (quiet) _hush.Stop();
        _quiet = quiet;
        _view.Opacity = quiet ? 0 : 1;
        SettleAgain();
    }

    private void SettleAgain()
    {
        if (OperatingSystem.IsWindows() && Win.Handle(this) is not 0 and var handle) Settle(handle);
    }

    private void Moved(object? sender, PixelPointEventArgs e) => Follow();
    private void Grown(object? sender, SizeChangedEventArgs e) => Follow();

    private void Follow()
    {
        if (_ball.Around is not { } screen || Bounds.Width < 1) return;
        var (at, left) = BubbleView.Beside(_ball.Her, PixelSize.FromSize(Bounds.Size, RenderScaling), screen.WorkingArea);
        _view.IsLeftOfHer = left;
        Position = at;
    }
}

/// <summary>At the bottom of the screen, while she herself is not on the desktop.</summary>
public sealed class StripWindow : AsideWindow
{
    public StripWindow(DeskModel desk) : base(desk)
    {
        Title = "澪汐在做什么";
        DataContext = desk;
        Content = new StripView();
        (Width, Height, IsHitTestVisible) = (820, 64, false);
        Opened += (_, _) =>
        {
            if (Screens.Primary is not { } screen) return;
            var size = PixelSize.FromSize(new Size(Width, Height), RenderScaling);
            Position = new PixelPoint(screen.WorkingArea.X + (screen.WorkingArea.Width - size.Width) / 2, screen.WorkingArea.Bottom - size.Height - 14);
        };
    }

    protected override void Settle(nint handle)
    {
        if (OperatingSystem.IsWindows()) Win.LetThrough(handle, true);
    }
}

public sealed class ConfirmWindow : Window
{
    private readonly ConfirmView _view = new();

    public ConfirmWindow(DeskModel desk, Question question)
    {
        Question = question;
        Title = "操作确认";
        DataContext = question;
        Content = _view;
        (Width, SizeToContent, CanResize, Topmost, WindowStartupLocation) = (500, SizeToContent.Height, false, true, WindowStartupLocation.CenterScreen);
        _view.Answered += yes =>
        {
            desk.Answer(question, yes);
            Close();
        };
        Closing += (_, _) => _view.Answer(false);          // closing the window is a no
        Opened += (_, _) =>
        {
            Activate();
            if (OperatingSystem.IsWindows())
            {
                Win.ShowIcon(Win.Handle(this));
                Win.ToFront(Win.Handle(this));
            }
            _view.No.Focus();
        };
    }

    public Question Question { get; }
}
