using Avalonia;
using Avalonia.Controls;
using Avalonia.Headless.XUnit;
using Avalonia.Styling;
using Userdive.App.Controls;
using Userdive.App.Models;

namespace Userdive.Tests;

public class FigureTests
{
    public static TheoryData<string> Outfits => [.. Wardrobe.All.Select(o => o.Id)];

    [AvaloniaTheory, MemberData(nameof(Outfits))]
    public void Every_outfit_is_complete(string id)
    {
        var outfit = Wardrobe.Find(id);
        Assert.Equal(id, outfit.Id);
        Assert.Equal((832, 1216), (Wardrobe.Picture(outfit, "figure").Width, Wardrobe.Picture(outfit, "figure").Height));
        Assert.All([.. Wardrobe.Moods, "blink"], name => Assert.Equal((176, 176), (Wardrobe.Picture(outfit, name).Width, Wardrobe.Picture(outfit, name).Height)));
        Assert.All([outfit.LeftEye, outfit.RightEye, outfit.Mouth], at => Assert.True(outfit.FaceRect.Deflate(20).Contains(at)));
        Assert.True(new Rect(Outfit.Whole).Contains(outfit.FaceRect));
    }

    [AvaloniaTheory]
    [InlineData(false), InlineData(true)]
    public void Every_mood_can_be_told_from_the_others(bool night)
    {
        var row = new WrapPanel { Margin = new Thickness(10) };
        foreach (var look in Pictures.Looks) row.Children.Add(new Figure { Look = look, Loud = 3, IsCalm = true, Width = 200, Height = 200 });
        foreach (var look in Pictures.Looks) row.Children.Add(new Figure { Look = look, IsCalm = true, Part = "face", Width = 64, Height = 64 });
        var window = new Window { Width = 1040, Height = 500, Content = row, RequestedThemeVariant = night ? ThemeVariant.Dark : ThemeVariant.Light };
        window.Show();
        Pictures.Shoot(window, night ? "Moods-night" : "Moods");
        window.Close();
    }

    [AvaloniaFact]
    public void The_whole_wardrobe_can_be_drawn()
    {
        var row = new WrapPanel();
        foreach (var outfit in Wardrobe.All) row.Children.Add(new Figure { Outfit = outfit.Id, Part = "full", IsCalm = true, Look = "speaking", Width = 300, Height = 440 });
        var window = new Window { Width = 1210, Height = 890, Content = row, RequestedThemeVariant = ThemeVariant.Dark };
        window.Show();
        Pictures.Shoot(window, "Wardrobe");
        window.Close();
    }

    [AvaloniaFact]
    public void Changing_clothes_reaches_everybody_and_strange_names_change_nothing()
    {
        var settings = new SettingsModel(new Recorder());
        var told = 0;
        void Count() => told++;
        Wardrobe.Changed += Count;
        try
        {
            settings.Outfit = Wardrobe.Find("snow");
            settings.Outfit = null!;                                         // a list that is being filled has no choice for a moment
            Assert.Equal(("snow", 1), (Wardrobe.Worn.Id, told));
            Assert.Equal("tide", Wardrobe.Find("armour").Id);
        }
        finally
        {
            Wardrobe.Changed -= Count;
            Wardrobe.Worn = Wardrobe.All[0];
        }
    }

    private static readonly Pose Quiet = default;

    [AvaloniaFact]
    public void She_can_be_drawn_in_every_pose()
    {
        var poses = new (string Look, Pose Pose)[]
        {
            ("off", Quiet), ("off", Quiet with { Look = new(-1, 0) }), ("off", Quiet with { Look = new(1, 0) }), ("off", Quiet with { Look = new(0, -1) }),
            ("off", Quiet with { Look = new(0.7f, 0.9f) }), ("off", Quiet with { Blink = 1 }),
            ("off", Quiet with { Time = 1.2f, Life = 1 }), ("off", Quiet with { Time = 3.4f, Life = 1 }), ("ask", Quiet with { Lag = new(1.2f, 0.3f), Look = new(-0.6f, 0) }),
            ("speaking", Quiet with { Talk = 1, Tilt = 0.03f }), ("speaking", Quiet with { Hop = 0.05f, Lag = new(0, -1) }), ("speaking", Quiet with { Hop = -0.06f }),
        };
        var row = new WrapPanel();
        foreach (var (look, pose) in poses) row.Children.Add(new Figure { Part = "bust", Look = look, Still = pose, Width = 300, Height = 300 });
        foreach (var (look, pose) in poses[..12]) row.Children.Add(new Figure { Part = "full", Look = look, Still = pose, Width = 300, Height = 420 });
        var window = new Window { Width = 1800, Height = 1460, Content = row, RequestedThemeVariant = ThemeVariant.Light };
        window.Show();
        Pictures.Shoot(window, "Poses");
        window.Close();
    }

    [Theory, MemberData(nameof(Outfits))]
    public void The_net_never_folds_over(string id)
    {
        // Where neighbours change places, the picture would be drawn inside out.
        var worn = Wardrobe.Find(id);
        foreach (var x in (float[])[-1, 0, 1])
        foreach (var y in (float[])[-1, 0, 1])
        foreach (var time in (float[])[0, 1.7f, 4.1f])
        {
            var pose = new Pose(time, 1.45f, new(x, y), new(-x * 1.4f, y * 1.4f), 0.1f, 0, 0, 1);
            var puppet = new Puppet(default, default, worn, "off", "off", 1, pose, false);
            for (var py = 0; py < 1216; py += 6)
            for (var px = 0; px < 832; px += 6)
            {
                var at = puppet.Bend(new(px, py));
                Assert.True(puppet.Bend(new(px + 6, py)).X > at.X && puppet.Bend(new(px, py + 6)).Y > at.Y, $"{id} folds at {px},{py} for {pose}");
            }
        }
    }

    [Fact]
    public void Standing_still_nothing_is_bent()
    {
        var puppet = new Puppet(default, default, Wardrobe.All[0], "off", "off", 1, default, false);
        for (var y = 0; y < 1216; y += 50) for (var x = 0; x < 832; x += 50) Assert.Equal(new SkiaSharp.SKPoint(x, y), puppet.Bend(new(x, y)));
    }

    /// <summary>A few seconds of her life as single pictures; only made when somebody wants to see them.</summary>
    [AvaloniaFact]
    public void Her_life_can_be_filmed()
    {
        var film = Environment.GetEnvironmentVariable("USERDIVE_FILM") is not null;
        var (big, small) = (new Figure { Part = "full", Width = 440, Height = 640 }, new Figure { Part = "bust", Width = 300, Height = 300 });
        var window = new Window { Width = 780, Height = 680, Content = new StackPanel { Orientation = Avalonia.Layout.Orientation.Horizontal, Children = { big, small } }, RequestedThemeVariant = ThemeVariant.Light };
        window.Show();
        for (var i = 0; i < (film ? 72 : 2); i++)
        {
            var t = i / 12f;
            var look = new SkiaSharp.SKPoint(MathF.Sin(t * 1.05f), MathF.Sin(t * 2.1f) * 0.6f);
            var lag = new SkiaSharp.SKPoint(-MathF.Cos(t * 1.05f - 0.5f) * 0.6f, 0.1f);
            var talks = i is > 48 and < 64;
            var pose = new Pose(t, 1, look, lag, talks ? 0.03f * MathF.Sin(t * 3.4f) : 0, i is > 48 and < 53 ? 0.05f * MathF.Sin((i - 48) / 5f * MathF.PI) : 0, i is 14 or 15 or 38 ? 1 : 0, talks ? MathF.Max(0, MathF.Sin(t * 11)) : 0);
            foreach (var f in (Figure[])[big, small]) (f.Still, f.Look) = (pose, talks ? "speaking" : "off");
            Pictures.Shoot(window, $"film/{i:00}");
        }
        window.Close();
    }
}
