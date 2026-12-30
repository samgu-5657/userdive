using SkiaSharp;
using Userdive.App.Controls;
using Userdive.App.Controls.Avatar;
using Userdive.Avatar3D;

namespace Userdive.Tests;

/// <summary>Real pictures of the 3D figure, where there is a graphics card and USERDIVE_PICTURES says where to put them.</summary>
public sealed class AvatarPictures
{
    internal static Pose At(float time = 0.4f, float x = 0, float y = 0, float tilt = 0, float blink = 0, float talk = 0) => new(time, 1, new(x, y), default, tilt, 0, blink, talk);

    internal static MonoGameAvatarRenderer? Card(string? root = null)
    {
        var r = new MonoGameAvatarRenderer(root) { Waits = true };
        for (var i = 0; i < 200 && r.IsGpuAvailable && !r.IsReady; i++) Thread.Sleep(50);
        if (r.IsReady) return r;
        r.Dispose();
        return null;
    }

    [Fact]
    public void Outfits()
    {
        if (Environment.GetEnvironmentVariable("USERDIVE_PICTURES") is not { Length: > 0 } folder) return;
        using var card = Card();
        if (card is null) return;
        using var sheet = new SKBitmap(Wardrobe.All.Length * 330, 480 + 330);
        using var canvas = new SKCanvas(sheet);
        canvas.Clear(SKColor.Parse("#F7F8FC"));
        foreach (var (o, n) in Wardrobe.All.Select((o, n) => (o, n)))
        {
            var (hair, accent, eye) = AvatarConfig.PaletteForOutfit(o.Id);
            var config = new AvatarConfig { OutfitId = o.Id, HairColorHex = hair, AccentColorHex = accent, EyeColorHex = eye };
            if (n % 2 == 1) config.Parts["hair"] = "short";
            config.Parts["accessory"] = (n % 3) switch { 0 => "none", 1 => "ribbon", _ => "shell" };
            foreach (var (variant, w, h, y) in new[] { (AvatarVariant.Full, 328, 480, 0), (AvatarVariant.Bust, 330, 330, 480) })
            {
                Assert.True(card.TryRender(new(config, variant, false, "off", At(x: n % 2 == 0 ? 0 : -0.8f), w, h, 0, false) { Slot = (n, y) }, out var f));
                using var data = SKData.CreateCopy(f.RgbaPixels);
                using var image = SKImage.FromPixels(new SKImageInfo(w, h, SKColorType.Rgba8888, SKAlphaType.Premul), data, w * 4);
                canvas.DrawImage(image, n * 330, y);
            }
        }
        using var file = File.Create(Path.Combine(folder, "Outfits.png"));
        sheet.Encode(file, SKEncodedImageFormat.Png, 90);
    }

    [Fact]
    public void Sheet()
    {
        if (Environment.GetEnvironmentVariable("USERDIVE_PICTURES") is not { Length: > 0 } folder) return;
        using var card = Card();
        if (card is null) return;
        var config = new AvatarConfig();
        if (Environment.GetEnvironmentVariable("USERDIVE_MODEL") is { Length: > 0 } own) (config.FullModelPath, config.BustModelPath) = (own, own);
        var shots = new (string Look, Pose Pose, AvatarVariant Variant, bool Face, int W, int H)[]
        {
            ("off", At(), AvatarVariant.Full, false, 684, 1000), ("off", At(x: 0.9f), AvatarVariant.Full, false, 684, 1000), ("speaking", At(x: -0.9f, talk: 0.7f), AvatarVariant.Full, false, 684, 1000),
            ("off", At(), AvatarVariant.Bust, false, 500, 500), ("thinking", At(x: 0.6f, y: -0.7f), AvatarVariant.Bust, false, 500, 500), ("acting", At(x: -0.8f), AvatarVariant.Bust, false, 500, 500),
            ("off", At(), AvatarVariant.Bust, true, 500, 500), ("halted", At(), AvatarVariant.Bust, true, 500, 500), ("gone", At(blink: 1), AvatarVariant.Bust, true, 500, 500),
        };
        using var sheet = new SKBitmap(2052 + 1500, 1500);
        using var canvas = new SKCanvas(sheet);
        canvas.Clear(SKColor.Parse("#F7F8FC"));
        var n = 0;
        foreach (var s in shots)
        {
            Assert.True(card.TryRender(new(config, s.Variant, s.Face, s.Look, s.Pose, s.W, s.H, 0, false) { Slot = n }, out var f), card.FallbackReason);
            using var data = SKData.CreateCopy(f.RgbaPixels);
            using var image = SKImage.FromPixels(new SKImageInfo(f.Width, f.Height, SKColorType.Rgba8888, SKAlphaType.Premul), data, f.Width * 4);
            canvas.DrawImage(image, n < 3 ? n * 684 : 2052 + (n - 3) % 3 * 500, n < 3 ? 0 : (n - 3) / 3 * 500);
            n++;
        }
        Directory.CreateDirectory(folder);
        using var file = File.Create(Path.Combine(folder, "Avatar.png"));
        sheet.Encode(file, SKEncodedImageFormat.Png, 90);
        File.WriteAllText(Path.Combine(folder, "Avatar.txt"), $"{card.BackendName}\nlast picture {card.LastMilliseconds:0.0} ms");
    }
}
