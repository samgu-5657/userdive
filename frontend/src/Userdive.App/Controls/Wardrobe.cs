using Avalonia;
using Avalonia.Media.Imaging;
using Avalonia.Platform;

namespace Userdive.App.Controls;

/// <summary>One outfit of 澪汐: a picture of the whole figure, and for every mood the piece with her face. docs/CHARACTER.md</summary>
/// <param name="Id">The folder in Assets/Portrait.</param>
/// <param name="FaceAt">The middle of her face in the picture.</param>
public sealed record Outfit(string Id, string Name, Point FaceAt)
{
    /// <summary>All pictures have this size; the pieces with the face are squares of Piece around FaceAt.</summary>
    public static readonly Size Whole = new(832, 1216);
    public const double Piece = 176;

    public Rect FaceRect => new(FaceAt.X - Piece / 2, FaceAt.Y - Piece / 2, Piece, Piece);
}

public static class Wardrobe
{
    /// <summary>Every mood that has a face of its own; "off" is the one in the picture itself.</summary>
    public static readonly string[] Moods = ["listening", "thinking", "acting", "paused", "ask", "halted", "speaking", "gone"];

    public static readonly Outfit[] All =
    [
        new("tide", "初汐", new(415, 195)), new("spray", "浪花", new(436, 264)), new("cloud", "云海", new(374, 204)), new("star", "星澜", new(448, 180)),
        new("blossom", "落樱", new(420, 204)), new("shell", "晴贝", new(446, 210)), new("snow", "暮雪", new(430, 224)),
    ];

    private static readonly Dictionary<string, Bitmap> Pictures = [];
    private static Outfit _worn = All[0];

    /// <summary>What she wears now, everywhere.</summary>
    public static Outfit Worn
    {
        get => _worn;
        set
        {
            if (_worn == value) return;
            _worn = value;
            Changed?.Invoke();
        }
    }

    public static event Action? Changed;

    public static Outfit Find(string? id) => Array.Find(All, o => o.Id == id) ?? All[0];

    /// <summary>name: figure or a mood. Read when it is needed for the first time.</summary>
    public static Bitmap Picture(Outfit outfit, string name)
    {
        var path = $"{outfit.Id}/{name}";
        if (Pictures.TryGetValue(path, out var known)) return known;
        using var stream = AssetLoader.Open(new Uri($"avares://Userdive.App/Assets/Portrait/{path}.webp"));
        return Pictures[path] = new Bitmap(stream);
    }
}
