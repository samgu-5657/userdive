using System.Text;
using System.Text.Json;

namespace Userdive.App.Controls.Avatar;

/// <summary>
/// Shared avatar customization config consumed by every variant (full, bust, face)
/// and preserved across 3D (MonoGame/VRM) and Live2D fallback switches.
/// </summary>
public sealed class AvatarConfig
{
    public const string DefaultOutfitId = "tide";
    public const string DefaultHairColor = "#7B78D8";
    public const string DefaultAccentColor = "#5B4BFF";
    public const string DefaultSkinColor = "#FFF2EC";
    public const string DefaultEyeColor = "#5C68E2";

    public string OutfitId { get; set; } = DefaultOutfitId;
    public string HairColorHex { get; set; } = DefaultHairColor;
    public string AccentColorHex { get; set; } = DefaultAccentColor;
    public string SkinColorHex { get; set; } = DefaultSkinColor;
    public string EyeColorHex { get; set; } = DefaultEyeColor;
    public string FullModelPath { get; set; } = "assets/avatar/full.vrm";
    public string BustModelPath { get; set; } = "assets/avatar/bust.vrm";
    public Dictionary<string, string> Parts { get; } = new(StringComparer.OrdinalIgnoreCase);

    public string ModelPathFor(AvatarVariant variant) =>
        variant == AvatarVariant.Full ? FullModelPath : BustModelPath;

    public AvatarConfig Clone()
    {
        var copy = new AvatarConfig
        {
            OutfitId = OutfitId,
            HairColorHex = HairColorHex,
            AccentColorHex = AccentColorHex,
            SkinColorHex = SkinColorHex,
            EyeColorHex = EyeColorHex,
            FullModelPath = FullModelPath,
            BustModelPath = BustModelPath,
        };
        foreach (var (k, v) in Parts) copy.Parts[k] = v;
        return copy;
    }

    public bool Matches(AvatarConfig other)
    {
        if (OutfitId != other.OutfitId ||
            HairColorHex != other.HairColorHex ||
            AccentColorHex != other.AccentColorHex ||
            SkinColorHex != other.SkinColorHex ||
            EyeColorHex != other.EyeColorHex ||
            FullModelPath != other.FullModelPath ||
            BustModelPath != other.BustModelPath ||
            Parts.Count != other.Parts.Count)
            return false;
        foreach (var (k, v) in Parts)
            if (!other.Parts.TryGetValue(k, out var ov) || ov != v) return false;
        return true;
    }

    /// <summary>Default palette matching 澪汐's outfit mood (blue-purple, white, soft pink accents).</summary>
    public static (string Hair, string Accent, string Eye) PaletteForOutfit(string outfitId) => outfitId switch
    {
        "spray" => ("#6E8EE6", "#4F6BFF", "#477AE6"),
        "cloud" => ("#8AA7EE", "#5B6DFF", "#5A89E8"),
        "star" => ("#6C5BD8", "#5B4BFF", "#6855E8"),
        "blossom" => ("#C5A7E8", "#7A62F5", "#7B6BE0"),
        "shell" => ("#9889DF", "#6254F0", "#6971DF"),
        "snow" => ("#B3BAE8", "#5E6CE0", "#6E7CE0"),
        _ => (DefaultHairColor, DefaultAccentColor, DefaultEyeColor),
    };

    /// <summary>
    /// What the painted colour is multiplied with to turn one colour into another; `from` is what the pictures were painted for. With `hue`
    /// both are first made equally bright and only so much of the difference counts: hair is painted light and has shades of its own, and
    /// would turn white or grey if it were simply multiplied.
    /// </summary>
    public static System.Numerics.Vector3 Dye(string to, string from, float hue = 0)
    {
        System.Numerics.Vector3 a = Hex(to), b = Hex(from);
        if (hue <= 0) return System.Numerics.Vector3.Clamp(a / System.Numerics.Vector3.Max(b, new(0.04f)), new(0.2f), new(3f));
        static System.Numerics.Vector3 Bright(System.Numerics.Vector3 c) => c / Math.Max(0.01f, Math.Max(c.X, Math.Max(c.Y, c.Z)));
        return System.Numerics.Vector3.Lerp(System.Numerics.Vector3.One, Bright(a) / System.Numerics.Vector3.Max(Bright(b), new(0.04f)), hue);
    }

    private static System.Numerics.Vector3 Hex(string hex)
    {
        var s = hex.Trim().TrimStart('#');
        return s.Length == 6 && int.TryParse(s, System.Globalization.NumberStyles.HexNumber, null, out var n) ? new System.Numerics.Vector3(n >> 16, n >> 8 & 255, n & 255) / 255 : System.Numerics.Vector3.One;
    }

    /// <summary>What an outfit makes of the three kinds of colour of one piece (AvatarMaterial.Mask; without a mask the first is for all of it).</summary>
    public (System.Numerics.Vector3 Main, System.Numerics.Vector3 Second, System.Numerics.Vector3 Third) Dyes(LoadedPrimitive piece)
    {
        var one = System.Numerics.Vector3.One;
        if (piece.Material.Mask >= 0)
        {
            var ((main, second), (mainWas, secondWas)) = (ClothForOutfit(OutfitId), ClothForOutfit(DefaultOutfitId));
            return (Dye(main, mainWas), Dye(second, secondWas, 0.7f), Dye(AccentColorHex, DefaultAccentColor, 0.7f));
        }
        return (piece.Role switch
        {
            "hair" => Dye(HairColorHex, DefaultHairColor, 0.42f), "eyes" => Dye(EyeColorHex, DefaultEyeColor, 0.8f), "skin" => Dye(SkinColorHex, DefaultSkinColor),
            "accent" => Dye(AccentColorHex, DefaultAccentColor, 0.7f), _ => one,
        }, one, one);
    }

    /// <summary>The two colours of the cloth. They follow from the outfit and are not written down: both ways of drawing know the outfit.</summary>
    public static (string Main, string Second) ClothForOutfit(string outfitId) => outfitId switch
    {
        "spray" => ("#3E63C6", "#7CC4F2"),
        "cloud" => ("#5C7FD0", "#B9D8F7"),
        "star" => ("#2A2560", "#7F86E8"),
        "blossom" => ("#8A6FC4", "#F2B8D6"),
        "shell" => ("#4F58B8", "#A9C6F5"),
        "snow" => ("#5A6592", "#C3D0F0"),
        _ => ("#27305F", "#6FA8EC"),
    };

    /// <summary>Written manually (no reflection) to stay WebAssembly / IsTrimmable safe.</summary>
    public string ToJson()
    {
        using var buffer = new MemoryStream();
        using (var w = new Utf8JsonWriter(buffer, new JsonWriterOptions { Indented = true }))
        {
            WriteTo(w);
        }
        return Encoding.UTF8.GetString(buffer.ToArray());
    }

    public void WriteTo(Utf8JsonWriter w)
    {
        w.WriteStartObject();
        w.WriteString("outfit_id", OutfitId);
        w.WriteString("hair_color", HairColorHex);
        w.WriteString("accent_color", AccentColorHex);
        w.WriteString("skin_color", SkinColorHex);
        w.WriteString("eye_color", EyeColorHex);
        w.WriteString("full_model", FullModelPath);
        w.WriteString("bust_model", BustModelPath);
        w.WriteStartObject("parts");
        foreach (var (k, v) in Parts) w.WriteString(k, v);
        w.WriteEndObject();
        w.WriteEndObject();
    }

    public static AvatarConfig FromJson(JsonElement root)
    {
        var cfg = new AvatarConfig();
        if (root.ValueKind != JsonValueKind.Object) return cfg;
        string Str(string name, string fallback) =>
            root.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String && v.GetString() is { Length: > 0 } s ? s : fallback;
        cfg.OutfitId = Str("outfit_id", DefaultOutfitId);
        cfg.HairColorHex = Str("hair_color", DefaultHairColor);
        cfg.AccentColorHex = Str("accent_color", DefaultAccentColor);
        cfg.SkinColorHex = Str("skin_color", DefaultSkinColor);
        cfg.EyeColorHex = Str("eye_color", DefaultEyeColor);
        cfg.FullModelPath = Str("full_model", cfg.FullModelPath);
        cfg.BustModelPath = Str("bust_model", cfg.BustModelPath);
        if (root.TryGetProperty("parts", out var parts) && parts.ValueKind == JsonValueKind.Object)
        {
            foreach (var prop in parts.EnumerateObject())
                if (prop.Value.ValueKind == JsonValueKind.String)
                    cfg.Parts[prop.Name] = prop.Value.GetString() ?? "";
        }
        return cfg;
    }

    public static AvatarConfig FromJsonString(string json)
    {
        using var doc = JsonDocument.Parse(json);
        return FromJson(doc.RootElement);
    }
}
