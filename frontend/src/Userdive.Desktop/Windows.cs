using System.ComponentModel;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Chrome;
using Avalonia.Input;
using Avalonia.Media;
using Avalonia.Platform;
using Avalonia.Platform.Storage;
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

/// <summary>A window without a frame that is always on top and never takes the keyboard.</summary>
public abstract class AsideWindow : Window
{
    protected AsideWindow()
    {
        WindowDecorations = WindowDecorations.None;
        Background = Brushes.Transparent;
        TransparencyLevelHint = [WindowTransparencyLevel.Transparent];
        (Topmost, ShowInTaskbar, ShowActivated, CanResize, Focusable) = (true, false, false, false, false);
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

    public BallWindow(DeskModel desk)
    {
        _desk = desk;
        Title = "悬浮的澪汐";
        DataContext = desk;
        Content = _view;
        Fit();
        _view.Body.PointerPressed += (_, e) =>
        {
            if (!e.GetCurrentPoint(this).Properties.IsLeftButtonPressed) return;
            (_press, _dragged) = ((this.PointToScreen(e.GetPosition(this)), Position), false);
            e.Pointer.Capture(_view.Body);
        };
        _view.Body.PointerMoved += (_, e) =>
        {
            if (_press is not { } press) return;
            var way = this.PointToScreen(e.GetPosition(this)) - press.Pointer;
            _dragged |= Math.Max(Math.Abs(way.X), Math.Abs(way.Y)) >= ToDrag;
            if (!_dragged) return;
            var to = press.Window + way;
            _view.Swing(new Vector(to.X - Position.X, to.Y - Position.Y));
            Position = to;
        };
        _view.Body.PointerReleased += (_, e) =>
        {
            if (_press is null) return;
            (_press, var dragged) = (null, _dragged);
            e.Pointer.Capture(null);
            if (!dragged)
            {
                _view.Press();
                return;
            }
            KeepOnScreen();
            ChooseSide();
            _desk.MoveBall(Position.X, Position.Y);
        };
        _desk.PropertyChanged += Changed;
        Closed += (_, _) => _desk.PropertyChanged -= Changed;
        Opened += (_, _) => Place();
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
        var side = _desk.BallSize * 2.2;         // the setting is the size of the old ball; head, shoulders and sound need more
        (Width, Height) = (side + BallView.ExtrasWidth, side);
    }

    private void Place()
    {
        var area = Where?.WorkingArea ?? new PixelRect(0, 0, 1280, 720);
        Position = _desk.BallAt is [var x, var y] ? new PixelPoint(x, y)
            : new PixelPoint(area.Right - (int)(Width * RenderScaling) - 30, area.Y + area.Height * 2 / 3);
        KeepOnScreen();
        _view.ButtonsLeft = IsOnTheRight();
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
        var left = IsOnTheRight();
        if (left == _view.ButtonsLeft) return;
        _view.ButtonsLeft = left;
        Position += new PixelVector((int)(BallView.ExtrasWidth * RenderScaling) * (left ? -1 : 1), 0);
        KeepOnScreen();
    }
}

public sealed class StripWindow : AsideWindow
{
    public StripWindow(DeskModel desk)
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
