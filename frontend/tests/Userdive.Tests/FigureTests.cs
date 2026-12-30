using Avalonia;
using SkiaSharp;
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
        Assert.All(Wardrobe.Moods, name => Assert.Equal((176, 176), (Wardrobe.Picture(outfit, name).Width, Wardrobe.Picture(outfit, name).Height)));
        Assert.Equal((256, 256), (Wardrobe.Picture(outfit, "small").Width, Wardrobe.Picture(outfit, "small").Height));
        Assert.All([.. outfit.Eyes.Values.SelectMany(e => new[] { e.Left, e.Right }), outfit.Mouth], at => Assert.True(outfit.FaceRect.Deflate(20).Contains(at)));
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

    [AvaloniaTheory, MemberData(nameof(Outfits))]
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
            if (Rig.All.TryGetValue(id, out var rig))
            {
                var turned = pose with { Body = new(-x, 0), Arm = 0.15f * x, Hand = -0.24f * x };
                foreach (var (layer, box) in rig.Layers)
                {
                    using var drawn = Wardrobe.Picture(worn, "parts/" + layer).PeekPixels();
                    Assert.Equal((box.Width, box.Height), (drawn.Width, drawn.Height));
                    for (var py = box.Top; py < box.Bottom - 6; py += 6)
                    for (var px = box.Left; px < box.Right - 6; px += 6)
                    {
                        if (drawn.GetPixelColor(px - box.Left, py - box.Top).Alpha < 8) continue;          // nothing is drawn there
                        // turned about a joint, neighbours may stand askew, but the corner between them must keep its sense
                        SKPoint at = rig.Move(layer, new(px, py), turned), a = rig.Move(layer, new(px + 6, py), turned) - at, b = rig.Move(layer, new(px, py + 6), turned) - at;
                        Assert.True(a.X * b.Y - a.Y * b.X > 4, $"{id}: {layer} folds at {px},{py} for {turned}");
                    }
                }
                continue;
            }
            for (var py = 0; py < 1216; py += 6)
            for (var px = 0; px < 832; px += 6)
            {
                var at = puppet.Bend(new(px, py));
                Assert.True(puppet.Bend(new(px + 6, py)).X > at.X && puppet.Bend(new(px, py + 6)).Y > at.Y, $"{id} folds at {px},{py} for {pose}");
            }
        }
    }

    [AvaloniaTheory, MemberData(nameof(Outfits))]
    public void Both_eyes_stay_equally_big_wherever_she_looks(string id)
    {
        var worn = Wardrobe.Find(id);
        foreach (var (face, eyes) in worn.Eyes)
        foreach (var x in (float[])[-1, 0, 1])
        foreach (var y in (float[])[-1, 0, 1])
        {
            var puppet = new Puppet(default, default, worn, "off", face, 1, new Pose(2.3f, 1, new(x, y), new(-x, 0), 0.05f, 0, 0, 0), false);
            (float W, float H) Size(Point eye)
            {
                float ex = (float)eye.X, ey = (float)eye.Y;
                return (puppet.Bend(new(ex + 10, ey), face).X - puppet.Bend(new(ex - 10, ey), face).X, puppet.Bend(new(ex, ey + 11), face).Y - puppet.Bend(new(ex, ey - 11), face).Y);
            }
            var (left, right) = (Size(eyes.Left), Size(eyes.Right));
            Assert.InRange(left.W / right.W, 0.96f, 1.04f);
            Assert.InRange(left.H / right.H, 0.96f, 1.04f);
            Assert.All([left.W / 20, right.W / 20, left.H / 22, right.H / 22], part => Assert.InRange(part, 0.94f, 1.06f));
        }
    }

    [AvaloniaTheory, MemberData(nameof(Outfits))]
    public void Her_head_stays_on_her_shoulders(string id)
    {
        // From the brow over chin and neck to the collar neighbouring points move nearly alike, so the neck is neither pulled nor pushed
        // aside. Only the crown may roll back a little: that is what makes the head look round.
        var worn = Wardrobe.Find(id);
        if (Rig.All.TryGetValue(id, out var rig))
        {
            // Taken apart into layers: the chin slides over the neck as she turns, but the head sits on the neck, and the neck on the body, however she turns, tilts and leans.
            foreach (var x in (float[])[-1, 1])
            foreach (var y in (float[])[-1, 1])
            foreach (var time in (float[])[0, 1.3f, 2.9f, 5.1f])
            {
                var pose = new Pose(time, 1.45f, new(x, y), new(-x, 0), 0.075f * x, 0, 0, 0) { Body = new(-x, 0), Arm = 0.15f, Hand = 0.24f };
                var apart = rig.Move("body", rig.Neck, pose) - rig.Move("head", rig.Neck, pose) + new SKPoint(0, rig.Sits);     // from where it sits at rest
                Assert.True(apart.Length < 16, $"{id}: the head is {apart} off the neck for {pose}");
                var elbow = rig.Move("arm", rig.Elbow, pose) - rig.Move("sleeve_l", rig.Elbow, pose);
                Assert.True(elbow.Length < 7, $"{id}: the forearm is {elbow} off the elbow");
            }
            return;
        }
        foreach (var x in (float[])[-1, 1])
        foreach (var y in (float[])[-1, 1])
        {
            var puppet = new Puppet(default, default, worn, "off", "off", 1, new Pose(0, 0, new(x, y), default, 0, 0, 0, 0), false);
            SKPoint Way(double down) { var at = new SKPoint((float)worn.FaceAt.X, (float)(worn.FaceAt.Y + down)); return puppet.Bend(at, "paused") - at; }
            for (var down = -100; down < 330; down += 10)
            {
                var pull = Way(down + 10) - Way(down);
                var much = down < -40 ? 1.7 : 1.0;
                Assert.True(Math.Abs(pull.X) < much && Math.Abs(pull.Y) < much * 0.8, $"{id}: {pull} at {down} below the face");
            }
            Assert.True(Math.Abs(Way(0).X) < 16, $"{id}: the face moves {Way(0).X}");
        }
    }

    [AvaloniaTheory, MemberData(nameof(Outfits))]
    public void The_eyes_follow_and_the_head_only_a_little(string id)
    {
        var worn = Wardrobe.Find(id);
        var eyes = worn.Eyes["off"];
        foreach (var side in (float[])[-1, 1])
        {
            var far = new SKPoint(side, 0);
            SKPoint At(SKPoint p, Pose pose) => new Puppet(default, default, worn, "off", "off", 1, pose, false).Bend(p, "off");
            SKPoint face = new((float)worn.FaceAt.X, (float)worn.FaceAt.Y), eye = new((float)eyes.Left.X, (float)eyes.Left.Y);
            var turned = Quiet with { Look = new(side * Figure.Turns, 0), Gaze = far, Body = new(side * Figure.Leans, 0) };
            var head = (At(face, turned) - At(face, Quiet)).X * side;
            Assert.InRange(head, 0.5f, 12f);                                                          // she turns, but not much
            Assert.True(head < (At(face, Quiet with { Look = far, Body = far }) - At(face, Quiet)).X * side * 0.6f, $"{id}: the head still goes {head}");
            Assert.True((At(eye, Quiet with { Gaze = far }) - At(eye, Quiet)).X * side > 2, $"{id}: the eyes do not follow");
        }
    }

    [AvaloniaFact]
    public void Standing_still_nothing_is_bent()
    {
        var puppet = new Puppet(default, default, Wardrobe.All[0], "off", "off", 1, default, false);
        var rig = Rig.All[Wardrobe.All[0].Id];
        for (var y = 0; y < 1216; y += 50)
        for (var x = 0; x < 832; x += 50)
        {
            Assert.Equal(new SKPoint(x, y + rig.Sits), puppet.Bend(new(x, y)));                                     // the head: as drawn, only a little lower
            foreach (var layer in (string[])["body", "arm", "sleeve_l", "sleeve_r"]) Assert.Equal(new SKPoint(x, y), rig.Move(layer, new(x, y), default));
        }
    }

    /// <summary>All outfits looking to all sides, side by side.</summary>
    [AvaloniaFact]
    public void Every_outfit_can_look_around()
    {
        var row = new WrapPanel();
        foreach (var outfit in Wardrobe.All)
            foreach (var (look, to) in new[] { ("off", new SKPoint(-1, 0.3f)), ("off", new(0, 0)), ("off", new(1, -0.3f)), ("listening", new(-1, 0)), ("thinking", new(0.6f, -0.8f)), ("acting", new(1, 0)), ("ask", new(-1, -0.5f)), ("halted", new(1, 0.5f)) })
                row.Children.Add(new Figure { Part = "bust", Outfit = outfit.Id, Look = look, Still = new Pose(1.2f, 1, to, new(-to.X * 0.4f, 0), 0, 0, 0, 0), Width = 240, Height = 240 });
        var window = new Window { Width = 1920, Height = 1680, Content = row, RequestedThemeVariant = ThemeVariant.Light };
        window.Show();
        Pictures.Shoot(window, "Looking");
        window.Close();
    }

    /// <summary>How the lids come down, for every outfit.</summary>
    [AvaloniaFact]
    public void Every_outfit_can_blink()
    {
        var row = new WrapPanel();
        foreach (var outfit in Wardrobe.All)
            foreach (var shut in (float[])[0, 0.35f, 0.7f, 1])
                row.Children.Add(new Figure { Part = "face", Outfit = outfit.Id, Look = "off", Still = new Pose(0, 0, default, default, 0, 0, shut, 0), Width = 230, Height = 230 });
        var window = new Window { Width = 1840, Height = 920, Content = row, RequestedThemeVariant = ThemeVariant.Light };
        window.Show();
        Pictures.Shoot(window, "Blink");
        window.Close();
    }

    /// <summary>Taken apart: to the left, straight on, to the right, up, down, and in the middle of a wave.</summary>
    [AvaloniaFact]
    public void Every_layer_moves_in_its_own_way()
    {
        var row = new WrapPanel();
        foreach (var (look, wave) in new[] { (new SKPoint(-1, 0), 0f), (new(0, 0), 0f), (new(1, 0), 0f), (new(0.3f, -1), 0f), (new(-0.3f, 1), 1f), (new(0.6f, 0), -1f) })
            row.Children.Add(new Figure { Part = "bust", Look = "off", Width = 600, Height = 600, Still = new Pose(1.2f, 1, look, new(-look.X * 0.6f, 0), 0, 0, 0, 0) { Body = new(look.X * 0.8f, 0), Arm = 0.15f * wave, Hand = 0.24f * wave } });
        var window = new Window { Width = 1800, Height = 1200, Content = row, RequestedThemeVariant = ThemeVariant.Light };
        window.Show();
        Pictures.Shoot(window, "Layers");
        window.Close();
    }

    /// <summary>A few seconds of her life as single pictures; only made when somebody wants to see them.</summary>
    [AvaloniaFact]
    public void Her_life_can_be_filmed()
    {
        var film = Environment.GetEnvironmentVariable("USERDIVE_FILM") is not null;
        var (big, small) = (new Figure { Part = "full", Width = 440, Height = 640 }, new Figure { Part = "bust", Width = 300, Height = 300 });
        var window = new Window { Width = 780, Height = 680, Content = new StackPanel { Orientation = Avalonia.Layout.Orientation.Horizontal, Children = { big, small } }, RequestedThemeVariant = ThemeVariant.Light };
        window.Show();
        // the same springs as in Figure.Live, at 24 pictures a second
        Vector look = default, speed = default, hair = default, hairSpeed = default, body = default, bodySpeed = default;
        var wishes = new (double From, Vector To)[] { (0, default), (1.0, new(-0.95, 0.1)), (2.6, new(0.95, -0.1)), (4.2, new(0.2, -0.8)), (5.2, new(-0.5, 0.6)), (6.2, default), (8.0, new(0.8, 0.2)), (9.0, default) };
        for (var i = 0; i < (film ? 240 : 2); i++)
        {
            var t = i / 24.0;
            var wanted = wishes.Last(w => w.From <= t).To;
            for (var k = 0; k < 5; k++)
            {
                const double d = 1 / 120.0;
                speed += ((wanted - look) * 90 - speed * 15) * d;
                look += speed * d;
                hairSpeed += (-speed * 9 - hair * 60 - hairSpeed * 4.6) * d;
                hair += hairSpeed * d;
                bodySpeed += ((look - body) * 60 - bodySpeed * 11.5) * d;
                body += bodySpeed * d;
            }
            var talks = t is > 6.4 and < 7.9;
            var (arm, hand) = Figure.Waving(t < 3 ? t - 0.2 : t - 6.3);
            var shut = new[] { 2.45, 4.9, 8.6 }.Select(b => (float)Figure.Lid(t - b)).Max();
            var pose = new Pose((float)t, talks ? 1.4f : 1, new((float)look.X, (float)look.Y), new((float)Math.Clamp(hair.X, -1.4, 1.4), (float)Math.Clamp(hair.Y, -1.4, 1.4)), talks ? 0.028f * MathF.Sin((float)t * 3.4f) : 0, 0, talks ? 0 : shut,
                                talks ? MathF.Max(0, MathF.Sin((float)t * 11) * 0.6f + MathF.Sin((float)t * 7.3f) * 0.5f) : 0) { Body = new((float)body.X, (float)body.Y), Arm = (float)arm, Hand = (float)hand };
            foreach (var f in (Figure[])[big, small]) (f.Still, f.Look) = (pose, talks ? "speaking" : "off");
            Pictures.Shoot(window, $"film/{i:000}");
        }
        window.Close();
    }
}
