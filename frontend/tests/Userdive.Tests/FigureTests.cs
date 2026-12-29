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
        Assert.Equal(new PixelSize(832, 1216), Wardrobe.Picture(outfit, "figure").PixelSize);
        Assert.All(Wardrobe.Moods, mood => Assert.Equal(new PixelSize(176, 176), Wardrobe.Picture(outfit, mood).PixelSize));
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
}
