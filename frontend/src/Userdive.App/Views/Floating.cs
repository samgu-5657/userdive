using System.ComponentModel;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Layout;
using Avalonia.Markup.Xaml;
using Avalonia.Threading;
using Userdive.App.Controls;
using Userdive.App.Models;

namespace Userdive.App.Views;

/// <summary>澪汐 on the desktop. A press on her is the microphone; the buttons come out when they are of use.</summary>
public partial class BallView : UserControl
{
    private readonly Figure _body;
    private readonly Viewbox _side;
    private readonly StackPanel _voice, _extras;
    private DeskModel? _desk;

    public BallView()
    {
        AvaloniaXamlLoader.Load(this);
        _body = this.FindControl<Figure>("TheBody")!;
        _side = this.FindControl<Viewbox>("TheSide")!;
        _voice = this.FindControl<StackPanel>("TheVoice")!;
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

    public const double ExtrasWidth = 32;
    public Control Body => _body;

    /// <summary>The buttons are on the side of the near edge; on the other one, with more room, is what she says.</summary>
    public bool ButtonsLeft
    {
        get => DockPanel.GetDock(_side) == Dock.Left;
        set => DockPanel.SetDock(_side, value ? Dock.Left : Dock.Right);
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
        if (e.PropertyName is nameof(DeskModel.Look) or nameof(DeskModel.IsMicOn)) Extras();
    }

    private void Extras()
    {
        _extras.Classes.Set("shown", IsPointerOver || _desk?.Look is "thinking" or "acting" or "paused");
        _voice.Classes.Set("shown", IsPointerOver || _desk?.IsMicOn == true);
    }
}

/// <summary>What was heard and what is being done, beside her head.</summary>
public partial class BubbleView : UserControl
{
    public BubbleView() => AvaloniaXamlLoader.Load(this);

    /// <summary>The corner that points at her is nearly sharp; the shell sits on the corner farthest from her.</summary>
    public bool IsLeftOfHer
    {
        set
        {
            CornerRadius Round(double r) => value ? new CornerRadius(r, r, 3, r) : new CornerRadius(r, r, r, 3);
            this.FindControl<Border>("Skin")!.CornerRadius = Round(15);
            this.FindControl<Border>("Line")!.CornerRadius = Round(11);
            this.FindControl<Trim>("Shell")!.HorizontalAlignment = value ? HorizontalAlignment.Left : HorizontalAlignment.Right;
        }
    }

    /// <summary>
    /// How long the words stay: null, until something else happens, while she works or waits for an answer; else long enough
    /// to read them, and then nothing is in the way. With the microphone off there is nothing to say at all.
    /// </summary>
    public static TimeSpan? Stays(string look, string text) => look switch
    {
        "off" => TimeSpan.Zero,
        "listening" or "halted" or "speaking" => TimeSpan.FromSeconds(Math.Clamp(3 + text.Length / 6.0, 4, 12)),
        _ => null,
    };

    /// <summary>
    /// Where the bubble belongs, all in pixels of the screen: beside her, on the side with more room, its lower corner at her cheek.
    /// If it is higher than the room above, it slides down; it never leaves the screen.
    /// </summary>
    public static (PixelPoint At, bool Left) Beside(PixelRect her, PixelSize bubble, PixelRect screen)
    {
        var left = her.X + her.Width / 2 > screen.X + screen.Width / 2;
        var x = left ? her.X - bubble.Width : her.Right;
        var y = her.Y + her.Height * 7 / 10 - bubble.Height;
        return (new PixelPoint(Math.Clamp(x, screen.X, Math.Max(screen.X, screen.Right - bubble.Width)),
                               Math.Clamp(y, screen.Y, Math.Max(screen.Y, screen.Bottom - bubble.Height))), left);
    }
}

/// <summary>The same at the bottom of the screen, for when she is not on the desktop.</summary>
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
