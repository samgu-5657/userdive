using System.Text.Json;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.ApplicationLifetimes;
using Userdive.App.Models;
using Page = Userdive.App.Models.Page;

namespace Userdive.Desktop;

/// <summary>
/// "Userdive --check": is this package whole? Used on the build machines after packing. Starts the real back end in its
/// try-out mode, which has no executor and starts no model, and opens every window once. Sends no input to anything.
/// </summary>
internal sealed class SelfCheck(DeskModel desk, PythonBackend backend, MainWindow main, Func<BallWindow?> ball, Func<Window?> words, string data)
{
    private readonly List<string> _wrong = [];

    public async Task Run(IClassicDesktopStyleApplicationLifetime life)
    {
        try
        {
            await Look();
        }
        catch (Exception e)
        {
            _wrong.Add(e.ToString());
        }
        await backend.Stop();
        try { Directory.Delete(data, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
        Console.WriteLine(_wrong.Count == 0 ? "check: everything is there" : "check failed:\n" + string.Join('\n', _wrong));
        if (Environment.GetEnvironmentVariable("USERDIVE_CHECK_REPORT") is { Length: > 0 } report)
            await File.WriteAllTextAsync(report, _wrong.Count == 0 ? "ok" : string.Join('\n', _wrong));
        life.Shutdown(_wrong.Count == 0 ? 0 : 1);
    }

    private async Task Look()
    {
        await Until("the back end greets and says what is missing", () => desk.Guide.Count >= 3 || desk.Fatal != "", 60);
        if (desk.Fatal != "") _wrong.Add(desk.Fatal);
        Is("the main window is open", main.IsVisible);
        foreach (var page in Enum.GetValues<Page>())
        {
            desk.OpenCommand.Execute(page);
            await Task.Delay(400);
        }

        if (Environment.GetEnvironmentVariable("USERDIVE_CHECK_FRAMES") is { Length: > 0 } frames) await Frames(frames);

        Tell("""{"event":"strip","open":true,"badge":"在听","look":"listening","text":"请说话"}""");
        Tell("""{"event":"ball","open":true,"size":66,"at":[]}""");
        await Task.Delay(900);
        var window = ball();
        Is("the ball is open", window is { IsVisible: true });
        var bubble = words();
        Is("what she says is beside her", bubble is BubbleWindow { IsVisible: true });
        if (window is not null && bubble is not null && OperatingSystem.IsWindows())
        {
            var apart = bubble.Position - window.Position;
            window.Position += new PixelVector(-40, -30);
            await Task.Delay(300);
            Is("it goes where she goes", bubble.Position - window.Position == apart);
            bool Both(bool top) => Win.IsOnTop(Win.Handle(window)) == top && Win.IsOnTop(Win.Handle(bubble)) == top;
            Is("she and her words are on top", Both(true));
            desk.Settings.IsOnTop = false;
            await Task.Delay(200);
            Is("other windows may cover them when they are not pinned", Both(false));
            desk.Settings.IsOnTop = true;
            await Task.Delay(200);
            Is("pinned again they are on top", Both(true));
        }
        if (OperatingSystem.IsWindows() && window is not null)
        {
            var handle = Win.Handle(window);
            var middle = window.PointToScreen(new Point(window.Width / 2, window.Height / 2));
            Is("the ball can be pressed", Win.At(middle.X, middle.Y) == handle);
            Is("the ball does not take the keyboard", Win.Front() != handle);
            Tell("""{"event":"ball_state","mic":false,"go_on":false,"loud":0,"through":true}""");
            await Task.Delay(300);
            Is("clicks go through the ball while the assistant works", Win.At(middle.X, middle.Y) != handle);
            if (bubble is not null)
            {
                var inside = bubble.PointToScreen(new Point(bubble.Bounds.Width / 2, bubble.Bounds.Height / 2));
                Is("clicks go through her words while the assistant works", Win.At(inside.X, inside.Y) != Win.Handle(bubble));
            }
            Tell("""{"event":"ball_state","mic":false,"go_on":false,"loud":0,"through":false}""");
            await Task.Delay(300);
            Is("the ball can be pressed again", Win.At(middle.X, middle.Y) == handle);
        }
        Tell("""{"event":"confirm","id":1,"action":"检查","window":"没有","reason":"这是检查，不会做任何事","seconds":30}""");
        await Task.Delay(900);
        Is("the question is open", desk.Question is not null);
        if (Environment.GetEnvironmentVariable("USERDIVE_CHECK_PAUSE") is { } pause && int.TryParse(pause, out var seconds))
            await Task.Delay(TimeSpan.FromSeconds(seconds));                   // time for a picture of the screen
        Tell("""{"event":"confirm_over","id":1}""");
        Tell("""{"event":"ball","open":false,"size":0,"at":[]}""");
        await Task.Delay(300);
        Is("the question is gone", desk.Question is null);
    }

    /// <summary>How smoothly the pages change: the time between pictures that really were drawn, written to a file.</summary>
    private async Task Frames(string file)
    {
        var compositor = Avalonia.Rendering.Composition.ElementComposition.GetElementVisual(main)!.Compositor;
        var lines = new List<string>();
        foreach (var (from, to) in new[] { (Page.Home, Page.Settings), (Page.Settings, Page.Home), (Page.Home, Page.Settings), (Page.Settings, Page.Home), (Page.Home, Page.Models), (Page.Models, Page.Home) })
        {
            desk.OpenCommand.Execute(from);
            await Task.Delay(900);
            var gaps = new List<double>();
            var clock = System.Diagnostics.Stopwatch.StartNew();
            desk.OpenCommand.Execute(to);
            for (var last = 0.0; last < 450;)
            {
                main.InvalidateVisual();
                await compositor.RequestCompositionBatchCommitAsync().Rendered;
                var now = clock.Elapsed.TotalMilliseconds;
                gaps.Add(now - last);
                last = now;
            }
            lines.Add($"{from} -> {to}: {gaps.Count} pictures, worst {gaps.Max():0} ms, over 20 ms: {gaps.Count(g => g > 20)}, usual {gaps.Order().ElementAt(gaps.Count / 2):0.0} ms");
        }
        await File.WriteAllLinesAsync(file, lines);
    }

    private void Tell(string json)
    {
        using var read = JsonDocument.Parse(json);
        desk.Take(read.RootElement.Clone());
    }

    private void Is(string what, bool so)
    {
        if (!so) _wrong.Add("not so: " + what);
    }

    private async Task Until(string what, Func<bool> done, int seconds)
    {
        for (var i = 0; i < seconds * 10 && !done(); i++) await Task.Delay(100);
        Is(what, done());
    }
}
