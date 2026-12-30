using Avalonia;
using Avalonia.Platform;
using SkiaSharp;

namespace Userdive.App.Controls;

/// <summary>One outfit of 澪汐: a picture of the whole figure, and for every mood the piece with her face. docs/CHARACTER.md</summary>
/// <param name="Id">The folder in Assets/Portrait.</param>
/// <param name="FaceAt">The middle of her face in the picture.</param>
/// <param name="Eyes">The middle of the left and the right iris for every face with open eyes. They differ by a few pixels from face to
/// face; measured wrongly, one eye would be stretched and look bigger than the other.</param>
public sealed record Outfit(string Id, string Name, Point FaceAt, Point Mouth, IReadOnlyDictionary<string, (Point Left, Point Right)> Eyes)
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
        new("tide", "初汐", new(415, 195), new(412, 220), Open(listening: [374, 185, 432, 172], thinking: [375, 187, 437, 174], acting: [375, 186, 436, 174], ask: [375, 188, 431, 175], halted: [376, 184, 434, 174])),
        new("spray", "浪花", new(436, 264), new(438, 291), Open(listening: [409, 258, 463, 258], thinking: [413, 257, 465, 259], acting: [412, 259, 464, 258], ask: [413, 260, 464, 259], halted: [412, 260, 463, 260])),
        new("cloud", "云海", new(374, 204), new(373, 233), Open(listening: [342, 193, 404, 193], thinking: [341, 191, 405, 191], acting: [342, 194, 403, 195], ask: [342, 195, 403, 193], halted: [342, 197, 403, 196], speaking: [341, 192, 405, 192])),
        new("star", "星澜", new(448, 180), new(441, 203), Open(listening: [403, 169, 465, 157], thinking: [402, 167, 464, 154], acting: [404, 169, 465, 161], ask: [404, 170, 463, 157], halted: [404, 171, 463, 158])),
        new("blossom", "落樱", new(420, 204), new(423, 225), Open(listening: [385, 195, 447, 179], thinking: [390, 195, 450, 180], acting: [387, 196, 449, 182], ask: [389, 198, 446, 183], halted: [388, 197, 447, 183])),
        new("shell", "晴贝", new(446, 210), new(436, 230), Open(listening: [403, 192, 468, 195], thinking: [404, 187, 470, 193], acting: [404, 193, 467, 197], ask: [404, 190, 468, 199], halted: [406, 193, 467, 197], speaking: [405, 188, 467, 194])),
        new("snow", "暮雪", new(430, 224), new(429, 246), Open(listening: [386, 213, 450, 197], thinking: [385, 211, 450, 199], acting: [389, 216, 454, 201], ask: [387, 215, 452, 201], halted: [387, 213, 448, 198], speaking: [388, 215, 450, 201])),
    ];

    /// <summary>x and y of the left iris, x and y of the right one. The picture itself, "off", has the same eyes as "listening".</summary>
    private static Dictionary<string, (Point, Point)> Open(int[] listening, int[] thinking, int[] acting, int[] ask, int[] halted, int[]? speaking = null)
    {
        static (Point, Point) Two(int[] at) => (new(at[0], at[1]), new(at[2], at[3]));
        var open = new Dictionary<string, (Point, Point)> { ["off"] = Two(listening), ["listening"] = Two(listening), ["thinking"] = Two(thinking), ["acting"] = Two(acting), ["ask"] = Two(ask), ["halted"] = Two(halted) };
        if (speaking is not null) open["speaking"] = Two(speaking);
        return open;
    }

    private static readonly Dictionary<string, SKImage> Pictures = [];
    private static readonly Lock Reading = new();
    private static readonly Dictionary<string, Relief> Reliefs = [];
    private static readonly Dictionary<string, (SKColor, SKColor)> Lids = [];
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

    /// <summary>How near each part of her is; made by packaging/depth.py.</summary>
    internal static Relief Depth(Outfit outfit)
    {
        lock (Reading)
        {
            if (Reliefs.TryGetValue(outfit.Id, out var known)) return known;
            using var stream = AssetLoader.Open(new Uri($"avares://Userdive.App/Assets/Portrait/{outfit.Id}/depth.png"));
            using var picture = SKBitmap.Decode(stream);
            return Reliefs[outfit.Id] = new Relief(picture);
        }
    }

    /// <summary>The colours of skin and lashes, taken from the picture beside the left eye.</summary>
    internal static (SKColor Skin, SKColor Lash) Lid(Outfit outfit)
    {
        lock (Reading)
        {
            if (Lids.TryGetValue(outfit.Id, out var known)) return known;
            using var pixels = Picture(outfit, "figure").PeekPixels();
            var (eye, other) = outfit.Eyes["off"];
            int x = (int)(eye.X + other.X) / 2, y = (int)(eye.Y + other.Y) / 2 - 2;
            var skin = pixels.GetPixelColor(x, y);                                          // between the eyes: neither red cheek nor shade
            var lash = skin;
            for (var j = -20; j < -6; j++) for (var i = -8; i < 9; i++)
                if (pixels.GetPixelColor((int)eye.X + i, (int)eye.Y + j) is var c && c.Red + c.Green + c.Blue < lash.Red + lash.Green + lash.Blue) lash = c;
            return Lids[outfit.Id] = (skin, lash);
        }
    }

    /// <summary>A layer that also exists six times as large, for what everybody looks at: her eyes. null: there is only the usual one.</summary>
    internal static SKImage? Fine(Outfit outfit, string name, string kind = "fine")
    {
        var path = $"{outfit.Id}/{kind}/{name}";
        lock (Reading) if (Coarse.Contains(path)) return null;
        if (AssetLoader.Exists(new Uri($"avares://Userdive.App/Assets/Portrait/{path}.webp"))) return Picture(outfit, kind + "/" + name);
        lock (Reading) Coarse.Add(path);
        return null;
    }

    private static readonly HashSet<string> Coarse = [];

    public static Outfit Find(string? id) => Array.Find(All, o => o.Id == id) ?? All[0];

    /// <summary>name: figure, a mood, or small, the bust for a row of thumbnails: seven whole figures at once fill the memory of the
    /// graphics card that Avalonia allows itself, and then every picture is sent there again for every frame. Read when it is needed for the first time, in whatever thread that is.</summary>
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

/// <summary>A coarse map of a figure: 0 is far behind, 1 is nearest. One value for every 8 pixels, and smooth in between.</summary>
internal sealed class Relief
{
    private const float Step = 8;
    private readonly float[] _near;
    private readonly int _w, _h;

    public Relief(SKBitmap picture)
    {
        (_w, _h) = (picture.Width, picture.Height);
        _near = new float[_w * _h];
        for (var y = 0; y < _h; y++) for (var x = 0; x < _w; x++) _near[y * _w + x] = picture.GetPixel(x, y).Red / 255f;
    }

    public float At(float x, float y)
    {
        x = Math.Clamp(x / Step - 0.5f, 0, _w - 1.001f);
        y = Math.Clamp(y / Step - 0.5f, 0, _h - 1.001f);
        int i = (int)x, j = (int)y, n = j * _w + i;
        float u = x - i, v = y - j;
        return (_near[n] * (1 - u) + _near[n + 1] * u) * (1 - v) + (_near[n + _w] * (1 - u) + _near[n + _w + 1] * u) * v;
    }
}
