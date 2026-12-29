using System.Text.Json;
using Avalonia.Controls;
using Avalonia.Headless;
using Avalonia.Headless.XUnit;
using Avalonia.Input;
using Avalonia.Threading;
using Avalonia.VisualTree;
using Userdive.App.Backend;
using Userdive.App.Controls;
using Userdive.App.Models;
using Userdive.App.Views;
using Page = Userdive.App.Models.Page;

namespace Userdive.Tests;

/// <summary>Remembers the orders, says what a test wants it to say.</summary>
internal sealed class Recorder : IBackend
{
    public List<string> Orders { get; } = [];
    public event Action<JsonElement>? Said;
    public void Order(string what, params object[] args) => Orders.Add(OrderLine.Write(what, args));
    public void Say(string json) => Said?.Invoke(JsonDocument.Parse(json).RootElement.Clone());
}

public class DeskTests
{
    private static (DeskModel Desk, Recorder Back) New(bool guideSeen = true)
    {
        var back = new Recorder();
        return (new DeskModel(back, a => a(), guideSeen), back);
    }

    [Fact]
    public void Orders_are_one_line_of_json_whatever_is_in_them()
    {
        var line = OrderLine.Write("typed", "写上“a\"b”\n第二行", 3, true);
        Assert.DoesNotContain('\n', line);
        var read = JsonDocument.Parse(line).RootElement;
        Assert.Equal("typed", read.GetProperty("do").GetString());
        Assert.Equal("写上“a\"b”\n第二行", read.GetProperty("args")[0].GetString());
        Assert.Throws<ArgumentException>(() => OrderLine.Write("x", 1.5));
    }

    [Fact]
    public void What_the_back_end_sets_is_not_sent_back_to_it()
    {
        var (desk, back) = New();
        back.Say("""{"event":"hello","can_act":true,"settings":{"strip":true,"ball":"大","engine":"必应","talk_key":"ctrl+k"},"choices":{"ball":["小","中","大"],"engine":["谷歌","必应"]}}""");
        Assert.Empty(back.Orders);
        Assert.Equal(("大", "必应", true), (desk.Settings.Ball, desk.Settings.Engine, desk.Settings.Strip));
        desk.Settings.Strip = false;
        desk.Settings.Ball = null;                                           // a list that is being filled has no choice for a moment
        Assert.Equal(["""{"do":"change","args":["strip",false]}"""], back.Orders);
        desk.Settings.IsNight = true;
        Assert.Single(back.Orders);                                          // the front end's own business
    }

    [Fact]
    public void Elsewhere_than_on_windows_nothing_offers_to_act()
    {
        var (desk, back) = New();
        back.Say("""{"event":"hello","can_act":false,"platform":"linux"}""");
        back.Say("""{"event":"state","mode":"plan","text":"","can_mic":true}""");
        Assert.False(desk.CanAct);
        Assert.False(desk.CanMic);
        Assert.False(desk.Settings.CanAct);
    }

    [Theory]
    [InlineData(false, false, Page.Guide), InlineData(true, false, Page.Home), InlineData(false, true, Page.Home)]
    public void The_first_start_opens_the_guide_only_if_something_needed_is_missing(bool seen, bool done, Page expected)
    {
        var (desk, back) = New(seen);
        back.Say($$"""{"event":"guide","steps":[{"id":"model","needed":true,"done":{{(done ? "true" : "false")}}},{"id":"eyes","needed":false,"done":false}]}""");
        Assert.Equal(expected, desk.Page);
        Assert.Equal(done, desk.IsGuideDone);
    }

    [Fact]
    public void Strange_events_change_nothing()
    {
        var (desk, back) = New();
        back.Say("{}");
        back.Say("""{"event":"tomorrow","x":1}""");
        back.Say("""{"event":"models"}""");
        back.Say("""{"event":"speech"}""");
        back.Say("""{"event":"guide","steps":"none"}""");
        Assert.Equal(Page.Home, desk.Page);
    }

    [Fact]
    public void The_models_that_listen_are_shown_and_can_be_changed()
    {
        var (desk, back) = New();
        Assert.False(desk.CanHear);                  // macOS and Linux never report any
        back.Say("""{"event":"speech","folder":"F","line":"已换成 X","using":{"title":"X","detail":"d","stop":"s"},"rows":[{"title":"X","detail":"1 MB","path":"x","using":true,"usable":true},{"title":"Y","detail":"2 MB","path":"y","using":false,"usable":true}]}""");
        Assert.True(desk.CanHear);
        Assert.Equal(("X", "d\ns", "已换成 X"), (desk.EarTitle, desk.EarDetail, desk.EarLine));
        Assert.Contains("F", desk.EarHow);
        desk.UseEarCommand.Execute(desk.Ears[1]);
        Assert.Equal(["""{"do":"use_speech","args":["y"]}"""], back.Orders);
        back.Say("""{"event":"speech","rows":[],"using":null}""");
        Assert.Equal("还没有听写模型", desk.EarTitle);
    }

    [Fact]
    public void A_question_is_answered_once_and_goes_away_when_its_time_is_over()
    {
        var (desk, back) = New();
        back.Say("""{"event":"confirm","id":7,"action":"关闭","window":"网页","reason":"会丢内容","seconds":30}""");
        desk.Answer(desk.Question!, false);
        Assert.Null(desk.Question);
        Assert.Equal(["""{"do":"answer","args":[7,false]}"""], back.Orders);
        back.Say("""{"event":"confirm","id":8,"action":"关闭","window":"网页","reason":"会丢内容","seconds":30}""");
        back.Say("""{"event":"confirm_over","id":7}""");
        Assert.NotNull(desk.Question);
        back.Say("""{"event":"confirm_over","id":8}""");
        Assert.Null(desk.Question);
    }

    [AvaloniaTheory]
    [InlineData(Key.Enter, PhysicalKey.Enter), InlineData(Key.Escape, PhysicalKey.Escape), InlineData(Key.Space, PhysicalKey.Space)]
    public void No_key_pressed_by_accident_agrees_to_anything(Key key, PhysicalKey physical)
    {
        var view = new ConfirmView { DataContext = new Question(1, "关闭浏览器", "网页 - Edge", "会丢失没有保存的内容", 30) };
        var answers = new List<bool>();
        view.Answered += answers.Add;
        var window = new Window { Width = 500, Height = 380, Content = view };
        window.Show();
        Pictures.Shoot(window, "Confirm");
        window.KeyPress(key, RawInputModifiers.None, physical, null);
        window.KeyRelease(key, RawInputModifiers.None, physical, null);
        Dispatcher.UIThread.RunJobs();
        Assert.Equal([false], answers);
        view.Answer(true);                                                   // too late
        Assert.Equal([false], answers);
        window.Close();
    }

    [AvaloniaFact]
    public void Typing_and_enter_sends_and_empties_the_line()
    {
        var (desk, back) = New();
        var window = new Window { Width = 1080, Height = 720, DataContext = desk, Content = new MainView() };
        window.Show();
        Dispatcher.UIThread.RunJobs();
        window.GetVisualDescendants().OfType<TextBox>().Single(t => t.Name == "Entry").Focus();
        window.KeyTextInput("打开记事本");
        window.KeyPress(Key.Enter, RawInputModifiers.None, PhysicalKey.Enter, null);
        Dispatcher.UIThread.RunJobs();
        Assert.Contains("""{"do":"typed","args":[""", back.Orders.Single());
        Assert.Equal("", desk.Draft);
        window.Close();
    }

    [AvaloniaTheory]
    [InlineData(false), InlineData(true)]
    public void The_ball_and_the_strip_can_be_drawn(bool night)
    {
        var (desk, _) = New();
        desk.Settings.IsCalm = true;
        (desk.Look, desk.StripLook, desk.StripBadge, desk.StripText) = ("paused", "listening", "在听", "请说话。再按 Ctrl+Alt+Shift+V 关闭麦克风");
        desk.CanGoOn = true;
        var ball = new BallView { Width = 99 + BallView.ExtrasWidth, Height = 99 };
        var stack = new StackPanel { Children = { ball, new StripView { Width = 820 } } };
        var window = new Window
        {
            Width = 840, Height = 180, DataContext = desk, Content = stack,
            RequestedThemeVariant = night ? Avalonia.Styling.ThemeVariant.Dark : Avalonia.Styling.ThemeVariant.Light,
        };
        window.Show();
        for (var i = 0; i < 30; i++) { Dispatcher.UIThread.RunJobs(); AvaloniaHeadlessPlatform.ForceRenderTimerTick(); }
        Pictures.Shoot(window, night ? "Floating-night" : "Floating");
        window.Close();
    }

    [AvaloniaFact]
    public void Every_icon_can_be_drawn()
    {
        var row = new WrapPanel();
        foreach (var kind in Icon.Kinds) row.Children.Add(new Icon { Kind = kind, Size = 48, Margin = new Avalonia.Thickness(12) });
        var window = new Window { Width = 740, Height = 320, Content = row };
        window.Show();
        Pictures.Shoot(window, "Icons");
        window.Close();
    }
}
