using Avalonia;
using Avalonia.Controls;
using Avalonia.Headless;
using Avalonia.Headless.XUnit;
using Avalonia.Media;
using Avalonia.Platform;
using Avalonia.Styling;
using Avalonia.VisualTree;
using Userdive.Landing;

namespace Userdive.Tests;

public class LandingTests
{
    private static readonly Release Sample = Release.Parse("""
        {"version":"0.1.0","files":[
          {"system":"windows","name":"Userdive-0.1.0-windows-x64.msi","address":"https://github.com/samgu-5657/userdive/releases/download/v0.1.0/a.msi","size":125829120},
          {"system":"macos","name":"Userdive-0.1.0-macos-arm64.dmg","address":"https://github.com/samgu-5657/userdive/releases/download/v0.1.0/b.dmg","size":125829120},
          {"system":"macos","name":"Userdive-0.1.0-macos-x64.dmg","address":"https://github.com/samgu-5657/userdive/releases/download/v0.1.0/c.dmg","size":125829120},
          {"system":"linux","name":"elsewhere","address":"https://example.com/d","size":1}]}
        """)!;

    private static LandingModel Model(string system, Release? release) => new(system, release, Changelog.Parse(Release.Read("CHANGELOG.md")!));

    [AvaloniaTheory]
    [InlineData("Landing", 1280, false), InlineData("Landing-night", 1280, true), InlineData("Landing-phone", 390, false)]
    public void The_page_can_be_drawn(string name, int width, bool night)
    {
        var view = new LandingView { DataContext = Model("windows", night ? null : Sample) };
        view.SetValue(App.Controls.Figure.IsCalmProperty, true);
        var window = new Window { Width = width, Height = width < 760 ? 10400 : 7600, Content = view, RequestedThemeVariant = night ? ThemeVariant.Dark : ThemeVariant.Light };
        window.Show();
        Pictures.Shoot(window, name);
        window.Close();
    }

    [AvaloniaFact]
    public void Nobody_on_the_page_moves()
    {
        var view = new LandingView { DataContext = Model("windows", Sample) };
        var window = new Window { Width = 1280, Height = 5600, Content = view };
        window.Show();
        string Drawn(string name)
        {
            using var picture = Pictures.Shoot(window, name);
            using var bytes = new MemoryStream();
            picture.Save(bytes, new Avalonia.Media.Imaging.PngBitmapEncoderOptions());
            return Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(bytes.ToArray()));
        }
        var all = view.GetVisualDescendants().OfType<App.Controls.Figure>().ToList();
        Assert.True(all.Count >= 15);                                        // the large ones, the moods, the outfits and those in the window
        Assert.All(all, f => Assert.True(f.IsPainted));
        Drawn("Any");
        var before = Drawn("Any");
        Thread.Sleep(300);
        window.MouseMove(new Avalonia.Point(200, 300));
        Assert.Equal(before, Drawn("Any"));
        ((LandingModel)view.DataContext).NextMoodCommand.Execute(null);      // a touch still changes her face
        Assert.NotEqual(before, Drawn("Any"));
        window.Close();
    }

    [AvaloniaTheory]
    [InlineData(1, 1), InlineData(60, 900), InlineData(320, 568), InlineData(3840, 2160)]
    public void No_size_breaks_the_page(int width, int height)
    {
        var window = new Window { Width = width, Height = height, Content = new LandingView { DataContext = Model("", null) } };
        window.Show();
        Pictures.Shoot(window, "Any");
        window.Width = 1280;
        Pictures.Shoot(window, "Any");
        window.Close();
    }

    [AvaloniaFact]
    public void Visitors_are_offered_the_file_for_their_system()
    {
        Assert.Equal("下载 Windows 版", Model("windows", Sample).DownloadWord);
        Assert.EndsWith("a.msi", Model("windows", Sample).DownloadAddress);
        Assert.Equal("", Model("macos", Sample).DownloadAddress);            // two files: the visitor has to choose
        Assert.Equal("", Model("", Sample).DownloadAddress);
        Assert.Equal("第一版正在打包", Model("windows", null).DownloadWord);
        Assert.DoesNotContain(Sample.Files, f => f.Name == "elsewhere");     // only files of this repository
    }

    [AvaloniaFact]
    public void Every_character_of_the_changelog_can_be_drawn_in_the_browser()
    {
        // A browser lends its fonts to nobody: what the font of the page lacks would be an empty box.
        foreach (var file in (string[])["NotoSansSC-Regular.ttf", "NotoSansSC-Bold.ttf"])
        {
            using var stream = AssetLoader.Open(new Uri($"avares://Userdive.App/Assets/Fonts/{file}"));
            Assert.True(FontManager.Current.TryGetGlyphTypeface(new Typeface("avares://Userdive.App/Assets/Fonts#Noto Sans SC",
                weight: file.Contains("Bold") ? FontWeight.Bold : FontWeight.Normal), out var font));
            var missing = (Release.Read("CHANGELOG.md")! + Release.Read("picks.json") + string.Concat(Hint.All.Select(h => h.Title + h.Words))).EnumerateRunes().Where(r => r.Value > 32 && !font.CharacterToGlyphMap.ContainsGlyph(r.Value)).Distinct().ToList();
            Assert.Empty(missing);
        }
    }

    [Fact]
    public void The_models_on_the_page_are_those_the_program_recommends()
    {
        var picks = ModelPick.Parse(Release.Read("picks.json")!);
        Assert.Equal(["20 GB 或更大", "16 GB", "12 GB，10 GB 也行", "8 GB", "更小"], picks.Select(p => p.Card));
        Assert.All(picks.SelectMany(p => p.Files), f => Assert.Matches(@"^https://huggingface\.co/[^/]+/[^/]+/resolve/main/.+\.gguf\?download=true$", f.Address));
        Assert.Equal(("模型 38.4 GB，其中 21.8 GB 留在硬盘上，不占显存", 3), (picks[0].Size, picks[0].Files.Count));
        Assert.Contains("改名为 Qwen4-35B-A3B-GSQ-RCO-Q3_K-00002-of-00002.gguf", picks[0].Files[1].Note);
        Assert.Equal(("模型 3.0 GB", "视觉文件，看图要用"), (picks[3].Size, picks[3].Files[^1].Note));
    }

    [AvaloniaFact]
    public void Visitors_with_windows_are_told_why_it_warns_them()
    {
        Assert.True(Model("windows", Sample).IsForWindows);
        Assert.False(Model("macos", Sample).IsForWindows || Model("", Sample).IsForWindows || Model("windows", null).IsForWindows);
        var view = new LandingView { DataContext = Model("windows", Sample) };
        view.SetValue(App.Controls.Figure.IsCalmProperty, true);
        var window = new Window { Width = 1280, Height = 800, Content = view };
        window.Show();
        var ask = view.GetVisualDescendants().OfType<Button>().Single(b => b.Tag as string == "Unsigned" && b.IsEffectivelyVisible);
        ask.RaiseEvent(new Avalonia.Interactivity.RoutedEventArgs(Button.ClickEvent));
        window.UpdateLayout();
        var box = view.FindControl<Border>("Unsigned")!;
        Assert.InRange(box.TranslatePoint(default, window)!.Value.Y, 60, 130);
        Assert.Contains(box.GetVisualDescendants().OfType<TextBlock>(), t => t.Text!.Contains("仍要运行"));
        window.Close();
    }

    [AvaloniaFact]
    public void The_link_of_the_program_leads_to_the_models()
    {
        var view = new LandingView { DataContext = Model("windows", Sample) };
        var window = new Window { Width = 1280, Height = 800, Content = view };
        window.Show();
        var whole = view.FindControl<ScrollViewer>("Whole")!;
        view.Show("anything");
        Avalonia.Threading.Dispatcher.UIThread.RunJobs();
        Assert.Equal(0, whole.Offset.Y);
        view.Show("models");
        Avalonia.Threading.Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        var top = view.FindControl<StackPanel>("Models")!.TranslatePoint(default, whole)!.Value.Y;
        Assert.InRange(top, 60, 130);                                       // below the bar that floats above the page
        window.Close();
    }

    [AvaloniaTheory]
    [InlineData("Noto Sans SC", FontWeight.Normal), InlineData("Noto Sans SC", FontWeight.Bold), InlineData("Smiley Sans Oblique", FontWeight.Normal)]
    public void Every_font_of_the_page_can_write_her_name(string family, FontWeight weight)
    {
        Assert.True(FontManager.Current.TryGetGlyphTypeface(new Typeface($"avares://Userdive.App/Assets/Fonts#{family}", weight: weight), out var font));
        Assert.All("澪汐".EnumerateRunes(), r => Assert.True(font.CharacterToGlyphMap.ContainsGlyph(r.Value), $"{r} is missing"));
    }

    [Fact]
    public void The_changelog_is_read()
    {
        var versions = Changelog.Parse("# x\n\n## [未发布]\n\n## [1.2.0] - 2027-01-02\n\n### 新增\n\n- 一**件**事，见[这里](https://a)\n  第二行\n- 又一件\n\n### 修复\n\n- 好了\n\n[1.2.0]: https://b\n");
        var only = Assert.Single(versions);
        Assert.Equal(("1.2.0", "2027-01-02"), (only.Title, only.Date));
        Assert.Equal([new Change("新增", "一件事，见这里第二行"), new Change("新增", "又一件"), new Change("修复", "好了")], only.Changes);
    }
}
