using Avalonia;
using Avalonia.Platform;
using SkiaSharp;

namespace Userdive.App.Controls;

/// <summary>One outfit of 澪汐: a picture of the whole figure, and for every mood the piece with her face. docs/CHARACTER.md</summary>
/// <param name="Id">The folder in Assets/Portrait.</param>
/// <param name="FaceAt">The middle of her face in the picture; the other points are the middle of each iris and of the mouth.</param>
public sealed record Outfit(string Id, string Name, Point FaceAt, Point LeftEye, Point RightEye, Point Mouth)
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
        new("tide", "初汐", new(415, 195), new(374, 185), new(434, 175), new(412, 220)),
        new("spray", "浪花", new(436, 264), new(413, 261), new(465, 261), new(438, 291)),
        new("cloud", "云海", new(374, 204), new(343, 195), new(404, 194), new(373, 233)),
        new("star", "星澜", new(448, 180), new(405, 174), new(465, 163), new(441, 203)),
        new("blossom", "落樱", new(420, 204), new(385, 198), new(451, 184), new(423, 225)),
        new("shell", "晴贝", new(446, 210), new(405, 190), new(467, 197), new(436, 230)),
        new("snow", "暮雪", new(430, 224), new(388, 214), new(449, 201), new(429, 246)),
    ];

    private static readonly Dictionary<string, SKImage> Pictures = [];
    private static readonly Lock Reading = new();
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

    /// <summary>name: figure, blink or a mood. Read when it is needed for the first time, in whatever thread that is.</summary>
    public static SKImage Picture(Outfit outfit, string name)
    {
        var path = $"{outfit.Id}/{name}";
        lock (Reading)
        {
            if (Pictures.TryGetValue(path, out var known)) return known;
            using var stream = AssetLoader.Open(new Uri($"avares://Userdive.App/Assets/Portrait/{path}.webp"));
            using var data = SKData.Create(stream);
            using var packed = SKImage.FromEncodedData(data);
            return Pictures[path] = packed.ToRasterImage(true);        // unpacked once, not for every frame
        }
    }
}
