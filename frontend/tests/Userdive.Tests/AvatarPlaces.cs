using Avalonia;
using Avalonia.Controls;
using Avalonia.Headless.XUnit;
using Avalonia.Styling;
using Avalonia.VisualTree;
using SkiaSharp;
using Userdive.App.Controls;
using Userdive.App.Controls.Avatar;
using Userdive.App.Models;
using Userdive.App.Views;
using Userdive.Landing;
using Page = Userdive.App.Models.Page;

namespace Userdive.Tests;

/// <summary>
/// Every place where she can be seen, drawn by the real views once flat and once in 3D, cut out and laid side by side. Where there is a
/// graphics card this also proves that no place was forgotten: every figure in every view has asked for its picture and got one.
/// </summary>
public sealed class AvatarPlaces
{
    private sealed record Place(int Number, string Name, Func<Control> View, Func<Figure, bool> Which, double Width = 1080, double Height = 720, bool Night = false);

    private static DeskModel Desk(Page page = Page.Home, bool full = true, Action<DeskModel>? then = null)
    {
        var (desk, _) = Pictures.Demo(full);
        desk.OpenCommand.Execute(page);
        then?.Invoke(desk);
        return desk;
    }

    private static MainView Program_(DeskModel desk) => new() { DataContext = desk };
    private static bool Is(Figure f, string part, double most = 9999) => f.Part == part && f.IsEffectivelyVisible && f.Bounds.Width <= most;

    private static IEnumerable<Place> Places()
    {
        yield return new(1, "主页", () => Program_(Desk()), f => Is(f, "full"));
        yield return new(2, "悬浮窗", () => new BallView { DataContext = Desk(then: d => d.Look = "listening"), Width = 150, Height = 110 }, f => Is(f, "bust"), 170, 130);
        yield return new(3, "菜单头像", () => Program_(Desk()), f => Is(f, "face", 60));
        yield return new(4, "后台没启动", () => Program_(Desk(then: d => d.Take(System.Text.Json.JsonDocument.Parse("""{"event":"fatal","text":"后台没有启动"}""").RootElement))), f => f.Look == "gone" && Is(f, "bust"));
        yield return new(5, "确认框", () => new ConfirmView { DataContext = new Question(1, "删除“旧的报告.docx”", "文件资源管理器", "删除后不能恢复", 30), Width = 460, Height = 420 }, f => Is(f, "bust"), 480, 440);
        yield return new(6, "文字条", () => new StripView { DataContext = Desk(then: d => { d.IsStripOpen = true; d.StripText = "打开记事本"; d.StripLook = "listening"; }) }, f => Is(f, "face"), 700, 120);
        yield return new(7, "指南页", () => Program_(Desk(Page.Guide, full: false)), f => f.Look == "speaking" && Is(f, "bust"));
        yield return new(8, "记忆页", () => Program_(Desk(Page.Memory, full: false)), f => f.Look == "thinking" && Is(f, "bust"));
        yield return new(9, "设置里的衣装", () => Program_(Desk(Page.Settings)), f => f.Outfit == "blossom" && Is(f, "bust"));
        yield return new(10, "官网首屏", Site, f => f.Name == "Star", 1280, 5600);
        yield return new(11, "官网表情卡", Site, f => f.Look == "halted" && Is(f, "bust"), 1280, 5600);
        yield return new(12, "官网换装按钮", Site, f => f.Outfit == "snow" && Is(f, "bust"), 1280, 5600);
        yield return new(13, "官网换装大图", Site, f => f.Name != "Star" && Is(f, "full"), 1280, 5600);
        yield return new(14, "官网页脚", Site, f => f.Look == "gone" && Is(f, "bust", 125), 1280, 5600);
        yield return new(15, "官网导航栏", Site, f => Is(f, "face", 45) && f.FindAncestorOfType<MainView>() is null, 1280, 5600);
    }

    private static Control Site() => new LandingView { DataContext = new LandingModel("windows", null, []) };

    /// <summary>Draws one view and cuts out all places in it.</summary>
    private static (SKBitmap[] Cuts, int Figures) Draw(Place[] places)
    {
        var p = places[0];
        var view = p.View();
        view.SetValue(Figure.IsCalmProperty, true);
        var window = new Window { Width = p.Width, Height = p.Height, Content = view, RequestedThemeVariant = p.Night ? ThemeVariant.Dark : ThemeVariant.Light };
        window.Show();
        using var picture = Pictures.Shoot(window, "Any");
        var all = window.GetVisualDescendants().OfType<Figure>().Where(f => f.IsEffectivelyVisible && f.Bounds.Width > 0).ToArray();
        using var stream = new MemoryStream();
        picture.Save(stream, new Avalonia.Media.Imaging.PngBitmapEncoderOptions());
        using var whole = SKBitmap.Decode(stream.ToArray());
        var cuts = places.Select(p =>
        {
            var her = all.FirstOrDefault(p.Which) ?? throw new InvalidOperationException($"nobody at {p.Number} {p.Name}: {string.Join(' ', all.Select(f => $"{f.Name}/{f.Part}/{f.Look}/{f.Bounds.Width}"))}");
            var at = her.TranslatePoint(default, window)!.Value;
            const int pad = 10;
            var cut = new SKBitmap((int)her.Bounds.Width + pad * 2, (int)her.Bounds.Height + pad * 2);
            using var c = new SKCanvas(cut);
            c.DrawBitmap(whole, -(float)at.X + pad, -(float)at.Y + pad);
            return cut;
        }).ToArray();
        window.Close();
        return (cuts, all.Length);
    }

    [AvaloniaFact]
    public void Every_place_shows_her_in_3D()
    {
        using var card = AvatarPictures.Card();
        if (card is null) return;                                   // no graphics card here: the way back is tested elsewhere
        var (renderer, mode) = (AvatarPipeline.Renderer3D, AvatarPipeline.Mode);
        const int cell = 250, name = 170, columns = 3;
        var places = Places().ToArray();
        using var sheet = new SKBitmap((name + cell * 2) * columns, (cell + 6) * ((places.Length + columns - 1) / columns));
        using var canvas = new SKCanvas(sheet);
        canvas.Clear(SKColor.Parse("#FFFFFF"));
        using var font = new SKFont(SKTypeface.FromFamilyName("Microsoft YaHei UI") ?? SKTypeface.Default, 17);
        using var ink = new SKPaint { Color = SKColor.Parse("#161B33"), IsAntialias = true };
        try
        {
            // the web page is one long view with six places in it; every other place has a view of its own
            foreach (var group in places.GroupBy(p => p.Number < 10 ? p.Number : 10).Select(g => g.ToArray()))
            {
                AvatarPipeline.Renderer3D = null;
                var (flats, _) = Draw(group);
                AvatarPipeline.Renderer3D = card;
                AvatarPipeline.Mode = AvatarRenderMode.Auto;
                var before = card.Drawn;
                var (deeps, figures) = Draw(group);
                Assert.True(card.IsGpuAvailable, card.FallbackReason);
                Assert.True(card.Drawn - before >= figures, $"{group[0].Name}: {figures} figures, {card.Drawn - before} pictures");
                foreach (var ((p, flat), deep) in group.Zip(flats).Zip(deeps))
                {
                var n = p.Number - 1;
                Assert.True(Differs(flat, deep), $"{p.Number} {p.Name} looks the same in 3D");
                float x = n % columns * (name + cell * 2), y = n / columns * (cell + 6);
                canvas.DrawText($"{p.Number}  {p.Name}", x + 8, y + cell / 2f, font, ink);
                foreach (var (picture, i) in new[] { (flat, 0), (deep, 1) })
                {
                    var scale = Math.Min((cell - 8f) / picture.Width, (cell - 8f) / picture.Height);
                    var to = SKRect.Create(x + name + i * cell + (cell - picture.Width * scale) / 2, y + (cell - picture.Height * scale) / 2, picture.Width * scale, picture.Height * scale);
                    using var image = SKImage.FromBitmap(picture);
                    canvas.DrawImage(image, to, new SKSamplingOptions(SKFilterMode.Linear, SKMipmapMode.Linear));
                }
                flat.Dispose();
                deep.Dispose();
                }
            }
        }
        finally { (AvatarPipeline.Renderer3D, AvatarPipeline.Mode) = (renderer, mode); }
        if (Environment.GetEnvironmentVariable("USERDIVE_PICTURES") is not { Length: > 0 } folder) return;
        using var file = File.Create(Path.Combine(folder, "Places.png"));
        sheet.Encode(file, SKEncodedImageFormat.Png, 90);
    }

    private static bool Differs(SKBitmap a, SKBitmap b)
    {
        if (a.Width != b.Width || a.Height != b.Height) return true;
        var n = 0;
        for (var y = 0; y < a.Height; y += 2) for (var x = 0; x < a.Width; x += 2) { var (p, q) = (a.GetPixel(x, y), b.GetPixel(x, y)); if (Math.Abs(p.Red - q.Red) + Math.Abs(p.Green - q.Green) + Math.Abs(p.Blue - q.Blue) > 40) n++; }
        return n > a.Width * a.Height / 4 / 20;
    }
}
