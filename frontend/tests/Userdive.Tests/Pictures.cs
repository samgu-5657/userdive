using Avalonia;
using Avalonia.Controls;
using Avalonia.Headless;
using Avalonia.Headless.XUnit;
using Avalonia.Media.Imaging;
using Avalonia.Styling;
using Avalonia.Threading;
using Avalonia.VisualTree;
using Userdive.App.Backend;
using Userdive.App.Controls;
using Userdive.App.Models;
using Userdive.App.Views;
using Page = Userdive.App.Models.Page;

namespace Userdive.Tests;

/// <summary>Draws every page the way it looks. With USERDIVE_PICTURES set to a folder, the pictures are kept there.</summary>
public class Pictures
{
    public static readonly string[] Looks = ["off", "listening", "thinking", "acting", "paused", "ask", "halted", "speaking", "gone"];

    internal static (DeskModel Desk, DemoBackend Back) Demo(bool full = true)
    {
        var back = new DemoBackend(_ => Task.CompletedTask, full);
        var desk = new DeskModel(back, a => a(), guideSeen: full);
        desk.Settings.IsCalm = true;
        back.Start();
        return (desk, back);
    }

    internal static WriteableBitmap Shoot(Window window, string name)
    {
        for (var i = 0; i < 6; i++)
        {
            Dispatcher.UIThread.RunJobs();
            AvaloniaHeadlessPlatform.ForceRenderTimerTick();
        }
        var picture = window.CaptureRenderedFrame() ?? throw new InvalidOperationException("nothing was drawn");
        if (Environment.GetEnvironmentVariable("USERDIVE_PICTURES") is { Length: > 0 } folder)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(Path.Combine(folder, name))!);
            picture.Save(Path.Combine(folder, name + ".png"), new PngBitmapEncoderOptions());
        }
        return picture;
    }

    private static Window Frame(DeskModel desk, bool night, double width = 1080, double height = 720) => new()
    {
        Width = width, Height = height, DataContext = desk, Content = new MainView(),
        RequestedThemeVariant = night ? ThemeVariant.Dark : ThemeVariant.Light,
    };

    [AvaloniaTheory]
    [InlineData(Page.Home, false), InlineData(Page.Home, true), InlineData(Page.Models, false), InlineData(Page.Memory, false)]
    [InlineData(Page.Settings, false), InlineData(Page.Settings, true), InlineData(Page.Guide, false)]
    public void Every_page_can_be_drawn(Page page, bool night)
    {
        var (desk, _) = Demo(full: page != Page.Guide);
        desk.Settings.IsNight = night;
        var window = Frame(desk, night);
        window.Show();
        desk.OpenCommand.Execute(page);
        Shoot(window, $"{page}{(night ? "-night" : "")}");
        window.Close();
    }

    [AvaloniaFact]
    public void The_models_that_listen_can_be_drawn()
    {
        var (desk, _) = Demo();
        var window = Frame(desk, false);
        window.Show();
        desk.OpenCommand.Execute(Page.Models);
        window.UpdateLayout();
        window.GetVisualDescendants().OfType<Avalonia.Controls.ScrollViewer>().First(s => s.IsEffectivelyVisible && s.Extent.Height > s.Viewport.Height).ScrollToEnd();
        Shoot(window, "Models-ears");
        window.Close();
    }

    /// <summary>She is on the desktop and listens: then the widest words stand beside the pearl, also in the smallest window.</summary>
    [AvaloniaFact]
    public void The_buttons_beside_the_pearl_can_be_drawn()
    {
        var (desk, _) = Demo();
        var window = Frame(desk, false, 860, 600);
        window.Show();
        (desk.IsBallOpen, desk.CanMic, desk.IsMicOn, desk.IsBusy) = (true, true, true, true);
        (desk.Doing, desk.DoingSeconds) = ("第 1/1 步（点击“进一步了解”）", 4);
        (desk.ModelState, desk.Loading) = ("starting", 46);
        Shoot(window, "Voice-on");
        (desk.IsBallOpen, desk.IsMicOn, desk.IsBusy, desk.Doing) = (false, false, false, "");
        Shoot(window, "Voice-off");
        desk.ModelState = "starting";
        Shoot(window, "Loading");
        window.Close();
    }

    [AvaloniaTheory]
    [InlineData(false), InlineData(true)]
    public void A_conversation_can_be_drawn(bool night)
    {
        var (desk, _) = Demo();
        var window = Frame(desk, night);
        window.Show();
        foreach (var text in (string[])["打开记事本，写上明天下午三点开会，然后保存", "给我讲个笑话"])
        {
            desk.Draft = text;
            desk.SendCommand.Execute(null);
        }
        desk.Take(System.Text.Json.JsonDocument.Parse("""{"event":"trouble","text":"模型没有启动：显存不够。请关掉占显存的程序，或在模型页把“显卡层数”调小"}""").RootElement);
        desk.IsBusy = true;
        desk.Look = "acting";
        Shoot(window, night ? "Talk-night" : "Talk");
        for (var i = 0; i < 6; i++)
        {
            desk.Draft = $"这是第 {i + 1} 句，写得长一点，看看对话多的时候会不会和下面的按钮叠在一起";
            desk.SendCommand.Execute(null);
        }
        Shoot(window, night ? "Talk-long-night" : "Talk-long");
        window.Close();
    }

    [AvaloniaFact]
    public void The_smallest_window_still_holds_everything()
    {
        var (desk, _) = Demo();
        var window = Frame(desk, false, 860, 600);
        window.Show();
        Shoot(window, "Small");
        window.Close();
    }
}
