using System.Runtime.CompilerServices;
using Userdive.App.Controls;

namespace Userdive.Tests;

/// <summary>The outfits in frontend/art/outfits, which the program does not offer at present. They are still tried on here, so that they
/// can come back as they are: move the folder to Assets/Portrait and the line to Wardrobe.All.</summary>
internal static class Stored
{
    [ModuleInitializer]
    internal static void Hang() => Wardrobe.Stored = [.. All.Select(o => o with { Home = "Userdive.Tests" })];

    internal static Outfit[] Everything => [.. Wardrobe.All, .. Wardrobe.Stored];

    private static readonly Outfit[] All =
    [
        new("spray", "浪花", new(436, 264), new(438, 291), Wardrobe.Open(listening: [409, 258, 463, 258], thinking: [413, 257, 465, 259], acting: [412, 259, 464, 258], ask: [413, 260, 464, 259], halted: [412, 260, 463, 260])),
        new("cloud", "云海", new(374, 204), new(373, 233), Wardrobe.Open(listening: [342, 193, 404, 193], thinking: [341, 191, 405, 191], acting: [342, 194, 403, 195], ask: [342, 195, 403, 193], halted: [342, 197, 403, 196], speaking: [341, 192, 405, 192])),
        new("star", "星澜", new(448, 180), new(441, 203), Wardrobe.Open(listening: [403, 169, 465, 157], thinking: [402, 167, 464, 154], acting: [404, 169, 465, 161], ask: [404, 170, 463, 157], halted: [404, 171, 463, 158])),
        new("blossom", "落樱", new(420, 204), new(423, 225), Wardrobe.Open(listening: [385, 195, 447, 179], thinking: [390, 195, 450, 180], acting: [387, 196, 449, 182], ask: [389, 198, 446, 183], halted: [388, 197, 447, 183])),
        new("shell", "晴贝", new(446, 210), new(436, 230), Wardrobe.Open(listening: [403, 192, 468, 195], thinking: [404, 187, 470, 193], acting: [404, 193, 467, 197], ask: [404, 190, 468, 199], halted: [406, 193, 467, 197], speaking: [405, 188, 467, 194])),
        new("snow", "暮雪", new(430, 224), new(429, 246), Wardrobe.Open(listening: [386, 213, 450, 197], thinking: [385, 211, 450, 199], acting: [389, 216, 454, 201], ask: [387, 215, 452, 201], halted: [387, 213, 448, 198], speaking: [388, 215, 450, 201])),
    ];
}
