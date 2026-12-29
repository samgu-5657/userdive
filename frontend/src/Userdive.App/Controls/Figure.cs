using Avalonia;
using Avalonia.Animation;
using Avalonia.Controls;
using Avalonia.Media;
using Avalonia.Media.Imaging;
using Avalonia.Platform;

namespace Userdive.App.Controls;

/// <summary>
/// 聆汐. Shows the picture for her mood, Assets/Portrait/{Part}-{Look}.webp, and fades from one to the next. A mood without
/// a picture of its own shows "off"; as long as there is no picture at all, the small diver of 0.1.0 is drawn instead.
/// </summary>
public sealed class Figure : Panel
{
    public static readonly StyledProperty<string> LookProperty = AvaloniaProperty.Register<Figure, string>(nameof(Look), "off");
    public static readonly StyledProperty<int> LoudProperty = AvaloniaProperty.Register<Figure, int>(nameof(Loud));
    public static readonly StyledProperty<string> PartProperty = AvaloniaProperty.Register<Figure, string>(nameof(Part), "face");

    public static readonly StyledProperty<bool> IsCalmProperty = Sprite.IsCalmProperty.AddOwner<Figure>();

    private static readonly Dictionary<string, Bitmap?> Pictures = [];
    private readonly CrossFade _fade = new(TimeSpan.FromMilliseconds(220));
    private Control? _shown;
    private CancellationTokenSource? _changing;

    /// <summary>The same words as Sprite.Look.</summary>
    public string Look { get => GetValue(LookProperty); set => SetValue(LookProperty, value); }
    public int Loud { get => GetValue(LoudProperty); set => SetValue(LoudProperty, value); }
    public bool IsCalm { get => GetValue(IsCalmProperty); set => SetValue(IsCalmProperty, value); }
    /// <summary>full: the whole figure; face: head and shoulders.</summary>
    public string Part { get => GetValue(PartProperty); set => SetValue(PartProperty, value); }

    /// <summary>Where the pictures are; tests put their own there.</summary>
    internal static Func<string, Stream?> Open { get; set; } = name =>
    {
        var address = new Uri($"avares://Userdive.App/Assets/Portrait/{name}.webp");
        return AssetLoader.Exists(address) ? AssetLoader.Open(address) : null;
    };

    internal static void Forget() => Pictures.Clear();

    public void Watch(Point at) => (_shown as Sprite)?.Watch(at);

    protected override void OnAttachedToVisualTree(VisualTreeAttachmentEventArgs e)
    {
        base.OnAttachedToVisualTree(e);
        Change();
    }

    protected override void OnPropertyChanged(AvaloniaPropertyChangedEventArgs change)
    {
        base.OnPropertyChanged(change);
        if (change.Property == LoudProperty && _shown is Sprite sprite) sprite.Loud = Loud;
        if (change.Property == LookProperty || change.Property == PartProperty) Change();
    }

    private static Bitmap? Picture(string part, string look)
    {
        var name = $"{part}-{look}";
        if (Pictures.TryGetValue(name, out var known)) return known;
        using var stream = Open(name);
        return Pictures[name] = stream is null ? null : new Bitmap(stream);
    }

    private async void Change()
    {
        if (TopLevel.GetTopLevel(this) is null) return;
        if ((Picture(Part, Look) ?? Picture(Part, "off")) is not { } picture)
        {
            if (_shown is not Sprite) Replace(new Sprite());
            var sprite = (Sprite)_shown!;
            (sprite.Look, sprite.Loud) = (Look, Loud);
            return;
        }
        if ((_shown as Image)?.Source == picture) return;
        var old = _shown;
        var image = new Image { Source = picture, Stretch = Stretch.Uniform };
        RenderOptions.SetBitmapInterpolationMode(image, BitmapInterpolationMode.HighQuality);
        if (old is null || IsCalm)
        {
            Replace(image);
            return;
        }
        _changing?.Cancel();
        var turn = _changing = new CancellationTokenSource();
        Children.Add(_shown = image);
        await _fade.Start(old, image, turn.Token);
        foreach (var gone in Children.Where(c => c != _shown).ToList()) Children.Remove(gone);
        if (_shown is not null) (_shown.Opacity, _shown.IsVisible) = (1, true);
    }

    private void Replace(Control control)
    {
        _changing?.Cancel();
        Children.Clear();
        Children.Add(_shown = control);
    }
}
