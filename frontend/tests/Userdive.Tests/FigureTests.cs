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
        var motion = new Motion();
        var wishes = new (double From, Vector To)[] { (0, default), (1.0, new(-0.95, 0.1)), (2.6, new(0.95, -0.1)), (4.2, new(0.2, -0.8)), (5.2, new(-0.5, 0.6)), (6.2, default), (8.0, new(0.8, 0.2)), (9.0, default) };
        for (var i = 0; i < (film ? 240 : 2); i++)
        {
            var t = i / 24.0;
            var wanted = wishes.Last(w => w.From <= t).To;
            motion.Look(1 / 24.0, wanted);
            var talks = t is > 6.4 and < 7.9;
            var shut = new[] { 2.45, 4.9, 8.6 }.Select(b => (float)Figure.Lid(t - b)).Max();
            var pose = motion.Pose(t, talks ? 1.4f : 1, talks ? 0.028 * Math.Sin(t * 3.4) : 0, 0, talks ? 0 : shut, talks ? Math.Max(0, Math.Sin(t * 11) * 0.6 + Math.Sin(t * 7.3) * 0.5) : 0, t < 3 ? t - 0.2 : t - 6.3);
            foreach (var f in (Figure[])[big, small]) (f.Still, f.Look) = (pose, talks ? "speaking" : "off");
            Pictures.Shoot(window, $"film/{i:000}");
        }
        window.Close();
    }

    /// <summary>All small scenes one after the other as single pictures; only made when somebody wants to see them.</summary>
    [AvaloniaFact]
    public void Her_scenes_can_be_filmed()
    {
        var film = Environment.GetEnvironmentVariable("USERDIVE_FILM") is not null;
        var (big, small) = (new Figure { Part = "full", Width = 440, Height = 640 }, new Figure { Part = "bust", Width = 560, Height = 560 });
        var window = new Window { Width = 1020, Height = 680, Content = new StackPanel { Orientation = Avalonia.Layout.Orientation.Horizontal, Children = { big, small } }, RequestedThemeVariant = ThemeVariant.Light };
        window.Show();
        var motion = new Motion();
        Beat rest = new(0.7, default, 0, 0, 0);
        List<Beat> beats = [rest];
        foreach (var scene in Motion.Scenes) beats.AddRange([.. scene.Beats, rest]);
        var total = (int)(beats.Sum(b => b.Lasts) * 24);
        // the film may be made in several runs side by side, each one part of it: "0/4" to "3/4"
        var share = Environment.GetEnvironmentVariable("USERDIVE_FILM")?.Split('/') is [var a, var b2] ? (Of: int.Parse(b2), Mine: int.Parse(a)) : (Of: 1, Mine: 0);
        for (var i = 0; i < (film ? total : 2); i++)
        {
            var (t, into) = (i / 24.0, i / 24.0);
            var beat = beats[^1];
            foreach (var b in beats) if ((into -= b.Lasts) < 0) { beat = b; break; }
            motion.Step(1 / 24.0, beat);
            var pose = motion.Pose(t, 1, 0, 0, 0, beat.Face == "speaking" ? Math.Max(0, Math.Sin(t * 11) * 0.5) : 0, t - 0.4);
            if (i * share.Of / total != share.Mine && film) continue;
            foreach (var f in (Figure[])[big, small]) (f.Still, f.Look) = (pose, beat.Face == "" ? "off" : beat.Face);
            Pictures.Shoot(window, $"scenes/{i:000}");
        }
        window.Close();
    }

    /// <summary>However much is asked of her, every joint stays within what it allows and nothing comes off.</summary>
    [AvaloniaFact]
    public void The_skeleton_holds_her_together()
    {
        var rig = Rig.All["tide"];
        Assert.All(rig.Bones.Bones, b => Assert.True(b.Parent == "" || rig.Bones.Bones.Any(p => p.Name == b.Parent), $"{b.Name} hangs on nothing"));
        foreach (var much in (float[])[-9, -1, 1, 9])
        {
            var wild = new Pose(2.2f, 1.45f, new(much, much), new(much, much), much, 0, 0, 0) { Body = new(-much, 0), Lean = much, Arm = much, Hand = -much, Raise = Math.Abs(much), Gaze = new(much, -much) };
            var held = rig.Bones.Hold(wild);
            Assert.InRange(held.Lean, rig.Bones["hips"].Least, rig.Bones["hips"].Most);
            Assert.InRange(held.Tilt - held.Lean, rig.Bones["neck"].Least, rig.Bones["neck"].Most);
            Assert.InRange(held.Arm, rig.Bones["elbow_l"].Least, rig.Bones["elbow_l"].Most);
            Assert.InRange(held.Lag.X, -1.4f, 1.4f);
            Assert.True((rig.Move("arm", rig.Elbow, held) - rig.Move("sleeve_l", rig.Elbow, held)).Length < 7, "the forearm came off the elbow");
            Assert.True((rig.Move("neck", rig.Neck, held) - rig.Move("body", rig.Neck, held)).Length < 7, "the neck came off the shoulders");
        }
        var small = Quiet with { Tilt = 0.1f, Arm = 0.1f, Look = new(0.5f, 0) };
        Assert.Equal(small, rig.Bones.Hold(small));                                    // within its reach a joint does exactly what it is asked
    }

    /// <summary>In every scene, at every moment: both eyes as wide as each other.</summary>
    [AvaloniaFact]
    public void Both_eyes_stay_equally_wide_in_every_scene()
    {
        var rig = Rig.All["tide"];
        float Wide(string side, Pose o) { var box = rig.Layers.First(l => l.Name == "white_" + side).Box; return (rig.Move("white_" + side, new(box.Right - 2, box.MidY), o) - rig.Move("white_" + side, new(box.Left + 2, box.MidY), o)).Length; }
        foreach (var (name, beats) in Motion.Scenes)
        {
            var motion = new Motion();
            foreach (var beat in beats)
                for (var t = 0.0; t < beat.Lasts; t += 0.1)
                {
                    motion.Step(0.1, beat);
                    var pose = rig.Bones.Hold(motion.Pose(t, 1, 0, 0, 0, 0, -1));
                    Assert.True(MathF.Abs(Wide("l", pose) / Wide("r", pose) - 1) < 0.05f, $"{name}: {Wide("l", pose)} and {Wide("r", pose)}");
                }
        }
    }

    [AvaloniaFact]
    public void The_drawn_lids_go_from_open_to_shut()
    {
        var rig = Rig.All["tide"];
        Assert.Equal(30, rig.Shut.Length);
        Assert.Equal((0f, 1f), (rig.Shut[0], rig.Shut[^1]));
        Assert.Equal(rig.Shut.Order(), rig.Shut);
        foreach (var sheet in (string[])["blink_l", "blink_r"]) Assert.Equal((768, 540), (Wardrobe.Picture(Wardrobe.Find("tide"), sheet).Width, Wardrobe.Picture(Wardrobe.Find("tide"), sheet).Height));
        Assert.Equal((29, 29), (rig.Lid(1.5f).First, rig.Lid(1.5f).Second));
        for (var s = 0f; s <= 1; s += 0.01f)
        {
            var (a, b, part) = rig.Lid(s);
            Assert.InRange(rig.Shut[a] + (rig.Shut[b] - rig.Shut[a]) * part, s - 0.001f, s + 0.001f);
        }
    }

    /// <summary>One slow blink and one wink, large.</summary>
    [AvaloniaFact]
    public void A_slow_blink_can_be_seen()
    {
        var row = new WrapPanel();
        foreach (var shut in (float[])[0, 0.15f, 0.3f, 0.45f, 0.6f, 0.75f, 0.9f, 1]) row.Children.Add(new Figure { Part = "face", Outfit = "tide", Look = "off", Still = new Pose(0, 0, new(0.2f, 0), default, 0, 0, shut, 0), Width = 450, Height = 450 });
        foreach (var side in (float[])[-1, 1]) row.Children.Add(new Figure { Part = "face", Outfit = "tide", Look = side < 0 ? "listening" : "off", Still = new Pose(0, 0, new(side * 0.6f, 0), default, side * 0.15f, 0, 0, 0) { Wink = side }, Width = 450, Height = 450 });
        var window = new Window { Width = 1800, Height = 1350, Content = row, RequestedThemeVariant = ThemeVariant.Light };
        window.Show();
        Pictures.Shoot(window, "SlowBlink");
        window.Close();
    }

    /// <summary>Turning and tipping apart from each other: from left to right how far she turns, from top to bottom how far she tips her head.</summary>
    [AvaloniaFact]
    public void Every_angle_can_be_seen()
    {
        var row = new WrapPanel();
        foreach (var tip in (float[])[0, -0.28f, 0.28f])
        foreach (var turn in (float[])[-1, -0.5f, 0, 0.5f, 1])
            row.Children.Add(new Figure { Part = "bust", Outfit = "tide", Look = "off", Width = 480, Height = 480, Still = new Pose(0, 0, new(turn, 0), default, tip, 0, 0, 0) { Gaze = new(turn * 0.5f, 0), Body = new(turn * 0.5f, 0) } });
        var window = new Window { Width = 2400, Height = 1440, Content = row, RequestedThemeVariant = ThemeVariant.Light };
        window.Show();
        Pictures.Shoot(window, "Angles");
        window.Close();
    }

    /// <summary>Sixty steps of turning to each side, large and quite still: what the painter goes by (packaging/layers/turn.py). Only made when asked for.</summary>
    [AvaloniaFact]
    public void Her_turns_can_be_laid_out()
    {
        var all = Environment.GetEnvironmentVariable("USERDIVE_TURNS") is not null;
        var figure = new Figure { Part = "bust", Outfit = "tide", Look = "off", Width = 1024, Height = 1024 };
        var window = new Window { Width = 1024, Height = 1024, Content = figure, RequestedThemeVariant = ThemeVariant.Light };
        window.Show();
        var rig = Rig.All["tide"];
        List<string> places = [];
        foreach (var side in (int[])[-1, 1])
        {
            // two seconds of one real movement: the eyes go first, the head follows, the hair comes last and swings on
            var motion = new Motion();
            motion.Step(1, default);
            for (var i = 1; i <= (all ? 60 : 1); i++)
            {
                motion.Step(1 / 30.0, new Beat(2, new(side, 0.06), side * 0.05, 0, 0, Eyes: new Vector(side * 0.9, 0.1)));
                var pose = motion.Pose(i / 30.0, 0.7f, 0, 0, 0, 0, -1);
                figure.Still = pose;
                var name = $"{(side < 0 ? "left" : "right")}_{i:00}";
                Pictures.Shoot(window, $"turns/{name}");
                var held = rig.Bones.Hold(pose);
                string At(string layer, SKPoint p) { var q = rig.Move(layer, p, held); return FormattableString.Invariant($"{(q.X - 215) * 2.56:0.0} {(q.Y - 7) * 2.56:0.0}"); }
                if (all && i is 1 or 60 && Environment.GetEnvironmentVariable("USERDIVE_PICTURES") is { Length: > 0 } maps)
                {
                    // where every pixel of every layer has gone to, so that what was painted can be brought back to its layer
                    using var file = new BinaryWriter(File.Create(Path.Combine(maps, "turns", $"map_{name}.bin")));
                    foreach (var (layer, box) in rig.Layers)
                        for (var y = box.Top; y < box.Bottom; y++)
                            for (var x = box.Left; x < box.Right; x++)
                            {
                                var to = rig.Move(layer, new(x + 0.5f, y + 0.5f), held);
                                file.Write((to.X - 215) * 2.56f);
                                file.Write((to.Y - 7) * 2.56f);
                            }
                }
                places.Add($"{name} {At("white_l", rig.LeftEye.At)} {At("white_r", rig.RightEye.At)} {At("shell", new(458, 144))} {At("flower", new(488, 150))} {held.Look.X:0.000}");
            }
        }
        if (all && Environment.GetEnvironmentVariable("USERDIVE_PICTURES") is { Length: > 0 } folder) File.WriteAllLines(Path.Combine(folder, "turns", "places.txt"), places);
        window.Close();
    }

    /// <summary>Turned as far as she can: no eye reaches over the edge of her face.</summary>
    [AvaloniaFact]
    public void No_eye_leaves_her_face()
    {
        var rig = Rig.All["tide"];
        foreach (var turn in (float[])[-1, -0.7f, -0.4f, 0, 0.4f, 0.7f, 1])
        {
            var pose = rig.Bones.Hold(Quiet with { Look = new(turn, 0), Gaze = new(turn, 0) });
            var (left, right) = (rig.Layers.First(l => l.Name == "white_l").Box, rig.Layers.First(l => l.Name == "white_r").Box);
            var farLeft = rig.Move("white_l", new(left.Left + 1, left.MidY), pose) - rig.Move("face", new(346, 197), pose);
            var farRight = rig.Move("face", new(461, 174), pose) - rig.Move("white_r", new(right.Right - 1, right.MidY), pose);
            Assert.True(farLeft.X > 1 && farRight.X > 1, $"turned {turn}: {farLeft.X:0.0} and {farRight.X:0.0} pixels of cheek are left");
        }
    }

    /// <summary>One turn to each side, as it happens, face only: ten moments each.</summary>
    [AvaloniaFact]
    public void A_turn_can_be_followed()
    {
        var row = new WrapPanel();
        foreach (var side in (int[])[-1, 1])
        {
            var motion = new Motion();
            motion.Step(1, default);
            for (var i = 0; i < 10; i++)
            {
                var pose = motion.Pose(i * 0.12, 0.7f, 0, 0, 0, 0, -1);
                row.Children.Add(new Figure { Part = "bust", Outfit = "tide", Look = "off", Width = 480, Height = 480, Still = pose });
                motion.Step(0.12, new Beat(2, new(side, 0.06), side * 0.05, side * 0.4, 0, Eyes: new Vector(side, 0.1)));
            }
        }
        var window = new Window { Width = 2400, Height = 1920, Content = row, RequestedThemeVariant = ThemeVariant.Light };
        window.Show();
        Pictures.Shoot(window, "Turning");
        window.Close();
    }

    /// <summary>What a scene asks for also happens: whoever writes a wink into a beat sees a wink.</summary>
    [AvaloniaFact]
    public void Every_wish_of_a_beat_reaches_her()
    {
        Pose After(Beat beat) { var motion = new Motion(); motion.Step(0.9, beat); return motion.Pose(0, 0, 0, 0, 0, 0, -1); }
        Beat still = new(1, default, 0, 0, 0);
        Assert.True(After(still with { Wink = 1 }).Wink > 0.9f && After(still with { Wink = -1 }).Wink < -0.9f);
        Assert.True(After(still with { Laugh = true }).Laugh > 0.9f);
        Assert.True(After(still with { Shut = 1 }).Blink > 0.9f);
        Assert.True(After(still with { Body = 1 }).Body.X > 0.7f);
        Assert.True(After(still with { Lean = 0.04 }).Lean > 0.02f);
        Assert.True(After(still with { Tilt = 0.2 }).Tilt > 0.15f);
        Assert.True(After(still with { Head = new(1, 0) }).Look.X > 0.7f);
        Assert.True(After(still with { Wave = true }).Raise > 0.9f);
    }
}
