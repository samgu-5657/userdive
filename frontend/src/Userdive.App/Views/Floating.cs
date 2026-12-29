using System.ComponentModel;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Markup.Xaml;
using Avalonia.Threading;
using Userdive.App.Controls;
using Userdive.App.Models;

namespace Userdive.App.Views;

/// <summary>澪汐 on the desktop. A press on it is the microphone; the two buttons come out when they are of use.</summary>
public partial class BallView : UserControl
{
    private readonly Figure _body;
    private readonly StackPanel _extras;
    private DeskModel? _desk;

    public BallView()
    {
        AvaloniaXamlLoader.Load(this);
        _body = this.FindControl<Figure>("TheBody")!;
        _extras = this.FindControl<StackPanel>("TheExtras")!;
        this.FindControl<Button>("Task")!.Click += (_, _) => _desk?.PressBallCommand.Execute("task");
        this.FindControl<Button>("Home")!.Click += (_, _) => _desk?.PressBallCommand.Execute("home");
        PointerEntered += (_, _) => Extras();
        PointerExited += (_, _) => Extras();
        DataContextChanged += (_, _) =>
        {
            if (_desk is not null) _desk.PropertyChanged -= Changed;
            _desk = DataContext as DeskModel;
            if (_desk is not null) _desk.PropertyChanged += Changed;
            Extras();
        };
    }

    public const double ExtrasWidth = 38;
    public Control Body => _body;

    /// <summary>The buttons are on the side with more room.</summary>
    public bool ButtonsLeft
    {
        get => DockPanel.GetDock(_extras) == Dock.Left;
        set => DockPanel.SetDock(_extras, value ? Dock.Left : Dock.Right);
    }

    public void Press()
    {
        _body.Poke();
        _desk?.PressBallCommand.Execute("mic");
    }

    /// <summary>She is carried about on the desktop. way: in pixels of the screen.</summary>
    public void Swing(Vector way) => _body.Swing(way / Math.Max(1, _body.Bounds.Width * (TopLevel.GetTopLevel(this)?.RenderScaling ?? 1)));

    private void Changed(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(DeskModel.Look)) Extras();
    }

    private void Extras() => _extras.Classes.Set("shown", IsPointerOver || _desk?.Look is "thinking" or "acting" or "paused");
}

/// <summary>What was heard and what is being done, at the bottom of the screen.</summary>
public partial class StripView : UserControl
{
    public StripView() => AvaloniaXamlLoader.Load(this);
}

/// <summary>
/// Asks before something that matters. "不要做" has the keyboard from the beginning, so that Enter never agrees by accident;
/// the time runs out in the back end, which takes silence for a no.
/// </summary>
public partial class ConfirmView : UserControl
{
    private readonly DispatcherTimer _clock = new() { Interval = TimeSpan.FromSeconds(1) };
    private int _seconds;
    private bool _answered;

    public ConfirmView()
    {
        AvaloniaXamlLoader.Load(this);
        No = this.FindControl<Button>("TheNo")!;
        Yes = this.FindControl<Button>("TheYes")!;
        No.Click += (_, _) => Answer(false);
        Yes.Click += (_, _) => Answer(true);
        KeyDown += (_, e) => { if (e.Key == Key.Escape) Answer(false); };
        Loaded += (_, _) => No.Focus();         // not earlier: what is not laid out yet cannot take the keyboard
        _clock.Tick += (_, _) => Count(_seconds - 1);
        DataContextChanged += (_, _) => { if (DataContext is Question q) Count(q.Seconds); };
    }

    public Button No { get; }
    public Button Yes { get; }
    public event Action<bool>? Answered;

    protected override void OnAttachedToVisualTree(VisualTreeAttachmentEventArgs e)
    {
        base.OnAttachedToVisualTree(e);
        _clock.Start();
    }

    protected override void OnDetachedFromVisualTree(VisualTreeAttachmentEventArgs e)
    {
        base.OnDetachedFromVisualTree(e);
        _clock.Stop();
    }

    public void Answer(bool yes)
    {
        if (_answered) return;
        _answered = true;
        Answered?.Invoke(yes);
    }

    private void Count(int seconds)
    {
        _seconds = Math.Max(0, seconds);
        this.FindControl<TextBlock>("Left")!.Text = $"{_seconds} 秒内不回答，就当作不要做";
        if (_seconds == 0) Answer(false);
    }
}
