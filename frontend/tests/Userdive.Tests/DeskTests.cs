using System.Text.Json;
using Avalonia;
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

    [AvaloniaFact]
    public void The_guide_shows_every_file_and_shows_it_again_when_it_is_there()
    {
        var (desk, back) = New();
        const string Files = """[{"of":"推荐：A","name":"a.gguf","size":"16.4 GB","link":"https://huggingface.co/x/resolve/main/a.gguf","note":""},{"of":"","name":"b.gguf","size":"1 GB","link":"https://huggingface.co/x/resolve/main/b.gguf","note":"改名为 c.gguf"}]""";
        void Say(string done) => back.Say("{\"event\":\"guide\",\"steps\":[{\"id\":\"model\",\"title\":\"大模型\",\"link\":\"https://huggingface.co/x\",\"needed\":true,\"done\":" + done + ",\"files\":" + Files + "}]}");
        Say("false");
        var window = new Window { Width = 1000, Height = 700, DataContext = desk, Content = new GuidePage() };
        window.Show();
        window.UpdateLayout();
        bool Sees(string text) => window.GetVisualDescendants().OfType<TextBlock>().Any(t => t.IsEffectivelyVisible && t.Text == text);
        Assert.True(Sees("a.gguf") && Sees("改名为 c.gguf") && Sees("去 Hugging Face"));
        Assert.False(Sees("下载地址"));
        Say("true");
        window.UpdateLayout();
        Assert.False(Sees("a.gguf") || Sees("去 Hugging Face"));
        var again = window.GetVisualDescendants().OfType<Button>().Single(b => b.IsEffectivelyVisible && b.Content as string == "下载地址");
        again.RaiseEvent(new Avalonia.Interactivity.RoutedEventArgs(Button.ClickEvent));
        window.UpdateLayout();
        Assert.True(Sees("a.gguf") && Sees("b.gguf"));
        window.Close();
    }

    [AvaloniaFact]
    public void The_model_page_says_which_card_there_is_and_how_much_of_it_is_used()
    {
        var (desk, back) = New();
        var window = new Window { Width = 1000, Height = 800, DataContext = desk, Content = new ModelsPage() };
        window.Show();
        bool Sees(string text) { window.UpdateLayout(); return window.GetVisualDescendants().OfType<TextBlock>().Any(t => t.IsEffectivelyVisible && t.Text == text); }
        bool Measured() => window.GetVisualDescendants().OfType<ProgressBar>().Any(b => Avalonia.Automation.AutomationProperties.GetName(b) == "已用的显存" && b.IsEffectivelyVisible);
        Assert.False(Sees("你的显卡"));                                          // not recognised: no box
        back.Say("""{"event":"card","name":"RX 7900 XT","memory":"19.9 GB","part":95,"words":"已用 18.9 GB，还剩 1.0 GB","program":"模型程序：ROCm 版","advice":"推荐 A：模型 3.0 GB"}""");
        Assert.True(Sees("推荐 A：模型 3.0 GB") && Sees("RX 7900 XT") && Sees("共 19.9 GB 显存") && Sees("已用 18.9 GB，还剩 1.0 GB") && Measured());
        Assert.Equal(95, desk.CardUsed);
        back.Say("""{"event":"card","name":"RX 7900 XT","memory":"19.9 GB","part":0,"words":"","program":""}""");
        Assert.True(Sees("共 19.9 GB 显存") && !Measured());                      // the size is known, the use is not
        back.Say("""{"event":"card","name":"UHD 630","memory":"","part":0,"words":"没有自己的显存","program":""}""");
        Assert.True(Sees("UHD 630") && Sees("没有自己的显存") && !Measured());
        window.Close();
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

    [Fact]
    public void One_button_calls_her_to_the_desktop_and_sends_her_home()
    {
        var (desk, back) = New();
        back.Say("""{"event":"hello","can_act":true,"platform":"win32"}""");
        Assert.Equal("打开澪汐", desk.HerWord);
        desk.OpenHerCommand.Execute(null);
        back.Say("""{"event":"state","mode":"voice","text":"","can_mic":true,"ball":true}""");
        Assert.Equal("收起澪汐", desk.HerWord);
        desk.OpenHerCommand.Execute(null);
        Assert.Equal(["""{"do":"choose","args":["voice"]}""", """{"do":"ball","args":[]}"""], back.Orders);
        back.Say("""{"event":"state","mode":"voice","text":"","can_mic":true,"ball":false}""");
        Assert.Equal("打开澪汐", desk.HerWord);                                  // and she comes again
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
        (desk.CanGoOn, desk.CanMic, desk.IsMicOn) = (true, true, true);
        var ball = new BallView { Width = 99 + BallView.ExtrasWidth, Height = 99 };
        var stack = new StackPanel { Children = { ball } };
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

    [AvaloniaTheory]
    [InlineData(false), InlineData(true)]
    public async Task The_way_around_comes_out_from_under_her_picture(bool night)
    {
        var (desk, _) = New();
        desk.Settings.IsCalm = true;
        var view = new MainView();
        var window = new Window { Width = 1080, Height = 720, DataContext = desk, Content = view, RequestedThemeVariant = night ? Avalonia.Styling.ThemeVariant.Dark : Avalonia.Styling.ThemeVariant.Light };
        window.Show();
        async Task Later(int ms) { await Task.Delay(ms); Dispatcher.UIThread.RunJobs(); AvaloniaHeadlessPlatform.ForceRenderTimerTick(); }
        var arrow = view.FindControl<Control>("Fold")!;
        bool PointsUp() => arrow.RenderTransform!.Value.M22 < -0.9;
        await Later(20);
        Assert.False(view.IsWayOpen);
        Assert.False(PointsUp());
        window.MouseMove(new Point(40, 30));                                                 // resting on her picture
        await Later(400);
        Assert.True(view.IsWayOpen);
        await Later(400);
        Assert.True(PointsUp());                                                             // the arrow has turned over
        Pictures.Shoot(window, night ? "Menu-night" : "Menu");
        window.MouseMove(new Point(50, 130));                                                // down into what came out
        await Later(400);
        Assert.True(view.IsWayOpen);
        window.MouseMove(new Point(700, 400));
        await Later(600);
        Assert.False(view.IsWayOpen);

        window.MouseMove(new Point(40, 30));
        window.MouseDown(new Point(40, 30), MouseButton.Left);
        window.MouseUp(new Point(40, 30), MouseButton.Left);
        window.MouseMove(new Point(700, 400));
        await Later(600);
        Assert.True(view.IsWayOpen);                                                         // a click holds it
        window.MouseDown(new Point(700, 300), MouseButton.Left);
        window.MouseUp(new Point(700, 300), MouseButton.Left);
        await Later(300);
        Assert.False(view.IsWayOpen);
        await Later(300);
        Assert.False(PointsUp());
        desk.OpenCommand.Execute(Page.Settings);
        Assert.Equal("设置", desk.PageWord);
        window.Close();
    }

    [AvaloniaFact]
    public void The_voice_can_be_switched_off_beside_the_button_that_sends_her_home()
    {
        var (desk, back) = New();
        var window = new Window { Width = 1080, Height = 720, DataContext = desk, Content = new MainView() };
        window.Show();
        back.Say("""{"event":"hello","can_act":true,"platform":"win32"}""");
        Dispatcher.UIThread.RunJobs();
        Button Voice() { Dispatcher.UIThread.RunJobs(); return window.GetVisualDescendants().OfType<Button>().Single(b => b.Name == "Voice"); }
        Assert.True(Voice().IsEffectivelyVisible && !Voice().IsEffectivelyEnabled);           // nobody is there yet who could listen
        back.Say("""{"event":"face","look":"listening"}""");
        back.Say("""{"event":"state","mode":"voice","text":"正在听的说明","mic":true,"can_mic":true,"ball":true}""");
        Assert.True(Voice().IsEffectivelyEnabled);
        Assert.Equal(("收起澪汐", "关闭语音"), (desk.HerWord, desk.VoiceWord));
        Assert.DoesNotContain(window.GetVisualDescendants().OfType<TextBlock>(), t => t.Text == "正在听的说明");      // the line under her name is gone
        back.Orders.Clear();
        Voice().Command!.Execute(Voice().CommandParameter);
        Assert.Equal(["""{"do":"voice_off","args":[]}"""], back.Orders);
        back.Say("""{"event":"face","look":"speaking"}""");
        Assert.Equal("关闭语音", desk.VoiceWord);                                            // also while she reads: that is when one looks for it
        back.Say("""{"event":"state","mode":"voice","text":"","mic":false,"can_mic":true,"ball":false}""");
        back.Orders.Clear();
        Voice().Command!.Execute(Voice().CommandParameter);
        Assert.Equal(["""{"do":"mic","args":[]}"""], back.Orders);
        back.Say("""{"event":"face","look":"off"}""");
        Assert.Equal(("打开澪汐", "打开语音"), (desk.HerWord, desk.VoiceWord));
        back.Say("""{"event":"face","look":"speaking"}""");
        Assert.Equal("停止朗读", desk.VoiceWord);
        window.Close();
    }

    [AvaloniaFact]
    public void One_sees_how_far_the_model_is_loaded_and_that_something_is_being_done()
    {
        var (desk, back) = New();
        var window = new Window { Width = 1080, Height = 720, DataContext = desk, Content = new MainView() };
        window.Show();
        bool Shown(string name) { Dispatcher.UIThread.RunJobs(); return window.GetVisualDescendants().OfType<ProgressBar>().Any(b => Avalonia.Automation.AutomationProperties.GetName(b) == name && b.IsEffectivelyVisible); }
        Assert.False(Shown("模型载入进度") || Shown("正在做事"));
        back.Say("""{"event":"model","state":"starting","name":"Muse","message":""}""");
        back.Say("""{"event":"loading","part":0.46}""");
        Assert.True(Shown("模型载入进度"));
        Assert.Equal("正在载入 46%", desk.ModelWord);
        back.Say("""{"event":"loading","part":0.95}""");
        Assert.Equal("马上就好", desk.ModelWord);                              // no number that stands still
        back.Say("""{"event":"model","state":"ready","name":"Muse","message":""}""");
        Assert.False(Shown("模型载入进度"));
        back.Say("""{"event":"doing","text":"点击“库”","seconds":3}""");
        Assert.True(Shown("正在做事"));
        Assert.Equal("3 秒", desk.DoingFor);
        back.Say("""{"event":"doing","text":"","seconds":0}""");
        Assert.False(Shown("正在做事"));
        desk.OpenCommand.Execute(Page.Settings);
        desk.DoCommand.Execute("logs_folder");
        Assert.Contains(back.Orders, o => o.Contains("logs_folder"));
        window.Close();
    }

    [AvaloniaFact]
    public void Beside_her_on_the_desktop_is_a_button_that_switches_the_voice_off()
    {
        var (desk, back) = New();
        var ball = new BallView { Width = 99 + BallView.ExtrasWidth, Height = 99 };
        var window = new Window { Width = 300, Height = 200, DataContext = desk, Content = ball };
        window.Show();
        bool Shown(string name) { Dispatcher.UIThread.RunJobs(); return ball.FindControl<StackPanel>(name)!.Classes.Contains("shown"); }
        back.Say("""{"event":"hello","can_act":true,"platform":"win32"}""");
        Assert.False(Shown("TheVoice"));
        back.Say("""{"event":"face","look":"speaking"}""");
        back.Say("""{"event":"state","mode":"voice","text":"","mic":true,"can_mic":true,"ball":true}""");
        Assert.True(Shown("TheVoice") && !Shown("TheExtras"));                               // without the mouse near her, and only this one
        back.Orders.Clear();
        ball.FindControl<Button>("Voice")!.Command!.Execute(null);
        foreach (var side in (int[])[62, 79, 101])                                           // small, middle, large
        {
            (ball.Width, ball.Height) = (side + BallView.ExtrasWidth, side);
            Dispatcher.UIThread.RunJobs();
            foreach (var name in (string[])["Voice", "Task", "Home"])
            {
                var button = ball.FindControl<Button>(name)!;
                var (top, end) = (button.TranslatePoint(default, ball)!.Value.Y, button.TranslatePoint(new Point(0, button.Bounds.Height), ball)!.Value.Y);
                Assert.True(top >= -0.5 && end <= side + 0.5, $"{name} at {side}: {top} to {end}");
            }
        }
        Assert.Equal(["""{"do":"voice_off","args":[]}"""], back.Orders);
        back.Say("""{"event":"state","mode":"voice","text":"","mic":false,"can_mic":true,"ball":true}""");
        Assert.False(Shown("TheVoice"));
        window.Close();
    }

    [AvaloniaFact]
    public void The_demo_on_the_website_knows_the_buttons_that_switch_off()
    {
        var (desk, _) = Pictures.Demo();
        desk.OpenHerCommand.Execute(null);
        desk.SwitchVoiceCommand.Execute(null);
        Assert.True(desk.IsBallOpen && desk.IsMicOn);
        desk.SwitchVoiceCommand.Execute(null);
        Assert.True(desk.IsBallOpen && !desk.IsMicOn);
        desk.SwitchVoiceCommand.Execute(null);
        desk.SleepCommand.Execute(null);
        Assert.Equal(("off", false, false), (desk.ModelState, desk.IsBallOpen, desk.IsMicOn));
        desk.SleepCommand.Execute(null);
        Assert.Equal("ready", desk.ModelState);
    }

    [AvaloniaFact]
    public void One_button_switches_her_model_off_and_on_again()
    {
        var (desk, back) = New();
        var window = new Window { Width = 860, Height = 600, DataContext = desk, Content = new MainView() };
        window.Show();
        back.Say("""{"event":"hello","can_act":true,"platform":"win32"}""");
        string[] Press()
        {
            Dispatcher.UIThread.RunJobs();
            var button = window.GetVisualDescendants().OfType<Button>().Single(b => b.Name == "Sleep");
            Assert.True(button.IsEffectivelyVisible && button.IsEffectivelyEnabled);
            back.Orders.Clear();
            button.Command!.Execute(null);
            return [.. back.Orders];
        }
        const string sleep = """{"do":"sleep","args":[]}""", wake = """{"do":"model","args":[]}""";
        foreach (var (state, word, order) in ((string, string, string)[])[("ready", "让澪汐休息", sleep), ("starting", "先不叫醒", sleep), ("foreign", "让澪汐休息", sleep),
                                                                          ("off", "叫醒澪汐", wake), ("failed", "叫醒澪汐", wake)])
        {
            back.Say($$"""{"event":"model","state":"{{state}}","name":"模型","message":""}""");
            Assert.Equal([order], Press());
            Assert.Equal(word, desk.SleepWord);
        }
        window.Close();
    }

    [AvaloniaFact]
    public void While_the_model_loads_the_home_page_shows_how_much_is_there()
    {
        var (desk, back) = New();
        var window = new Window { Width = 1080, Height = 720, DataContext = desk, Content = new MainView() };
        window.Show();
        back.Say("""{"event":"hello","can_act":true,"platform":"win32"}""");
        ProgressBar? Bar() { Dispatcher.UIThread.RunJobs(); return window.GetVisualDescendants().OfType<ProgressBar>().SingleOrDefault(b => b.Height == 10 && b.IsEffectivelyVisible); }
        Assert.Null(Bar());
        back.Say("""{"event":"model","state":"starting","name":"模型","message":""}""");
        Assert.True(Bar()!.IsIndeterminate);                                                 // nothing measured yet
        back.Say("""{"event":"loading","part":0.42}""");
        Assert.Equal((42.0, false, "42%"), (Math.Round(Bar()!.Value), Bar()!.IsIndeterminate, desk.LoadingWord));
        back.Say("""{"event":"doing","text":"第 1/1 步","seconds":2}""");
        Assert.Null(Bar());                                                                  // what she does stands in the same place
        back.Say("""{"event":"doing","text":"","seconds":0}""");
        Assert.NotNull(Bar());
        back.Say("""{"event":"loading","part":0.96}""");
        Assert.True(Bar()!.IsIndeterminate);
        back.Say("""{"event":"model","state":"ready","name":"模型","message":""}""");
        Assert.Null(Bar());
        window.Close();
    }

    [AvaloniaFact]
    public void The_switches_on_the_home_page_turn_on_and_off()
    {
        var (desk, back) = New();
        var window = new Window { Width = 1080, Height = 720, DataContext = desk, Content = new MainView() };
        window.Show();
        Dispatcher.UIThread.RunJobs();
        void Press(string name)
        {
            var button = window.GetVisualDescendants().OfType<Button>().Single(b => Avalonia.Automation.AutomationProperties.GetName(b) == name && b.Classes.Contains("bead"));
            button.Command!.Execute(button.CommandParameter);
        }
        back.Orders.Clear();
        var (speak, strip) = (desk.Settings.Speak, desk.Settings.Strip);
        Press("语音播报");
        Press("悬浮气泡的文字");
        Assert.Equal((!speak, !strip), (desk.Settings.Speak, desk.Settings.Strip));
        Press("语音播报");
        Press("悬浮气泡的文字");
        Assert.Equal((speak, strip), (desk.Settings.Speak, desk.Settings.Strip));
        Assert.Equal(4, back.Orders.Count);
        Assert.All(back.Orders, o => Assert.Contains("\"do\":\"change\"", o));

        Assert.True(desk.Settings.IsOnTop);                                                  // as it always was
        Press("头像和气泡置顶");
        Assert.False(desk.Settings.IsOnTop);
        Assert.Contains("会被别的窗口盖住", desk.Settings.OnTopTip);
        Press("头像和气泡置顶");
        Assert.True(desk.Settings.IsOnTop);
        Assert.Equal(4, back.Orders.Count);                                                  // the back end has nothing to do with it
        window.Close();
    }

    [Fact]
    public void What_was_said_stays_until_the_answer_was_read()
    {
        var (desk, _) = New();
        void Tell(string json) { using var read = System.Text.Json.JsonDocument.Parse(json); desk.Take(read.RootElement.Clone()); }
        void Strip(string look, string badge, string text) => Tell($$"""{"event":"strip","open":true,"badge":"{{badge}}","look":"{{look}}","text":"{{text}}"}""");
        Strip("listening", "在听", "请说话");
        Assert.False(desk.HasHeard);
        Strip("acting", "听到了", "打开记事本");
        Tell("""{"event":"write","kind":"you","text":"你：打开记事本"}""");
        Assert.Equal(("打开记事本", false), (desk.Heard, desk.HasHeard));                 // the line says it already
        Strip("acting", "在做", "启动记事本");
        Assert.True(desk.HasHeard);
        Strip("listening", "在听", "已经打开记事本");                                        // the result still belongs to it
        Assert.True(desk.HasHeard);
        Strip("listening", "在听", "写上");                                                  // a new sentence begins
        Assert.False(desk.HasHeard);
        Tell("""{"event":"write","kind":"you","text":"你：写上测试"}""");
        Tell("""{"event":"strip","open":false,"badge":"","look":"off","text":""}""");
        Assert.Equal("", desk.Heard);
    }

    [Fact]
    public void Her_words_are_beside_her_on_every_screen_and_never_on_her()
    {
        var screen = new PixelRect(1920, 0, 1920, 1040);                                     // the second of two screens
        var size = new PixelSize(260, 90);
        foreach (var x in (int[])[1920, 2300, 2900, 3400, 3840 - 79])
        foreach (var y in (int[])[0, 40, 500, 1040 - 79])
        {
            var her = new PixelRect(x, y, 79, 79);
            var (at, left) = BubbleView.Beside(her, size, screen);
            var bubble = new PixelRect(at, size);
            Assert.True(screen.Contains(bubble.TopLeft) && bubble.Right <= screen.Right && bubble.Bottom <= screen.Bottom, $"{bubble} is off the screen");
            Assert.False(bubble.Intersects(her));
            Assert.Equal(x > 2880, left);
        }
    }

    [Fact]
    public void Words_go_away_when_there_is_nothing_to_say()
    {
        Assert.Equal(TimeSpan.Zero, BubbleView.Stays("off", "按 Ctrl+Alt+Shift+V 开始说话"));
        Assert.Null(BubbleView.Stays("acting", "启动记事本"));                               // while she works or waits for an answer
        Assert.Null(BubbleView.Stays("paused", "请用鼠标确认"));
        Assert.InRange(BubbleView.Stays("listening", "好")!.Value.TotalSeconds, 4, 12);
        Assert.True(BubbleView.Stays("listening", new string('长', 60)) > BubbleView.Stays("listening", "好"));
    }

    [AvaloniaTheory]
    [InlineData(false), InlineData(true)]
    public void She_and_her_words_can_be_drawn_on_the_desktop(bool night)
    {
        // on a desktop with a dark and a light half, as large as they really are
        var back = new Grid { ColumnDefinitions = new ColumnDefinitions("*,*") };
        back.Children.Add(new Border { Background = Avalonia.Media.Brush.Parse("#20303C") });
        var light = new Border { Background = Avalonia.Media.Brush.Parse("#E9E4D8") };
        Grid.SetColumn(light, 1);
        back.Children.Add(light);
        var on = new Canvas();
        Grid.SetColumnSpan(on, 2);
        back.Children.Add(on);
        var states = new (string Look, int Loud, string Badge, string Text, string Heard)[]
        {
            ("off", 0, "麦克风关", "按 Ctrl+Alt+Shift+V 开始说话", ""), ("listening", 1, "在听", "请说话。再按 Ctrl+Alt+Shift+V 关闭麦克风", ""), ("listening", 4, "在听", "打开记事本，写上", ""),
            ("thinking", 0, "听到了", "打开记事本，写上测试，然后保存", ""), ("acting", 0, "在做", "启动记事本", "打开记事本，写上测试，然后保存"),
            ("paused", 0, "等你", "已经停下。要接着做，再点一下 ▶", "打开记事本，写上测试，然后保存"), ("ask", 0, "请确认", "请用鼠标确认：覆盖已有的文件", "保存到桌面"),
            ("halted", 0, "已停下", "听到“停”，可以接着说", "打开记事本"), ("speaking", 0, "在听", "已经写好并保存到桌面，文件名是“测试.txt”，里面有一行字", "打开记事本，写上测试，然后保存"), ("gone", 0, "", "", ""),
        };
        var side = 66 * 1.2;
        for (var i = 0; i < states.Length * 2; i++)
        {
            var (look, loud, badge, text, heard) = states[i % states.Length];
            var right = i >= states.Length;                                                  // she is on the right, her words on the left
            var (desk, _) = New();
            desk.Settings.IsCalm = true;
            (desk.Look, desk.Loud, desk.StripBadge, desk.StripText, desk.Heard) = (look, loud, badge, text, heard);
            var her = new Figure { Part = "ball", Look = look, Loud = loud, Width = side, Height = side, IsCalm = true, Outfit = Stored.Everything[i % 7].Id };
            var bubble = new BubbleView { DataContext = desk, IsLeftOfHer = right };
            on.Children.Add(her);
            on.Children.Add(bubble);
            var (x, y) = (right ? 960 - side - 20 : 20.0, 20 + i % states.Length * 100);
            Canvas.SetLeft(her, x);
            Canvas.SetTop(her, y);
            bubble.SizeChanged += (_, e) =>
            {
                Canvas.SetLeft(bubble, right ? x - e.NewSize.Width : x + side);
                Canvas.SetTop(bubble, y + side * 0.7 - e.NewSize.Height);
            };
            if (text == "") bubble.Opacity = 0;
        }
        var window = new Window { Width = 960, Height = 1030, Content = back, RequestedThemeVariant = night ? Avalonia.Styling.ThemeVariant.Dark : Avalonia.Styling.ThemeVariant.Light };
        window.Show();
        Pictures.Shoot(window, night ? "Desktop-night" : "Desktop");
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
