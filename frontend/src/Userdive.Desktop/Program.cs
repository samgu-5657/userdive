using System.ComponentModel;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Styling;
using Avalonia.Threading;
using Userdive.App.Controls;
using Userdive.App.Models;

namespace Userdive.Desktop;

internal static class Program
{
    private static FileStream? _lock;

    [STAThread]
    public static int Main(string[] args)
    {
        var checking = args.Contains("--check");
        if (!checking && !IsFirst())
        {
            if (OperatingSystem.IsWindows()) Win.ShowRunning(MainWindow.TitleText);
            return 0;
        }
        return Build(checking).StartWithClassicDesktopLifetime(args, ShutdownMode.OnExplicitShutdown);
    }

    /// <summary>One assistant for one user: held as long as this program runs, let go by the system however it ends.</summary>
    private static bool IsFirst()
    {
        try
        {
            Directory.CreateDirectory(Places.UserData());
            _lock = new FileStream(Path.Combine(Places.UserData(), "running.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
            return true;
        }
        catch (IOException) { return false; }
        catch (UnauthorizedAccessException) { return true; }
    }

    private static AppBuilder Build(bool checking) => AppBuilder.Configure(() => new DesktopApp(checking)).UsePlatformDetect()
        .With(new SkiaOptions { MaxGpuResourceSizeBytes = 96L << 20 });          // the usual 28 MB are little for a large figure behind blurred glass
}

/// <param name="checking">Opens everything against a back end that cannot act, looks whether it works, and ends with 0 or 1.</param>
internal sealed class DesktopApp(bool checking) : Application
{
    private PythonBackend? _backend;
    private DeskModel? _desk;
    private BallWindow? _ball;
    private AsideWindow? _words;                 // what was heard and what is done: beside her, or at the bottom of the screen without her
    private ConfirmWindow? _confirm;
    private bool _over;

    public override void Initialize() =>
        Styles.Add(new Userdive.App.Theme());

    public override void OnFrameworkInitializationCompleted()
    {
        base.OnFrameworkInitializationCompleted();
        if (ApplicationLifetime is not IClassicDesktopStyleApplicationLifetime life) return;
        if (OperatingSystem.IsWindows()) Figure.Mouse = Win.Mouse;           // elsewhere she looks at it over our own windows
        var places = Places.Find();
        if (checking) places = places with { Data = Path.Combine(Path.GetTempPath(), $"userdive-check-{Environment.ProcessId}") };
        var taste = Taste.Load(Path.Combine(places.Data, "config", "front.json"));

        _backend = new PythonBackend(places, checking);
        var desk = _desk = new DeskModel(_backend, a => Dispatcher.UIThread.Post(a), taste.GuideSeen);
        (desk.Settings.IsNight, desk.Settings.IsCalm, desk.Settings.IsOnTop, desk.Settings.Outfit) = (taste.Night, taste.Calm, taste.OnTop, Wardrobe.Find(taste.Outfit));
        RequestedThemeVariant = taste.Night ? ThemeVariant.Dark : ThemeVariant.Light;
        desk.Settings.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName is not (nameof(SettingsModel.IsNight) or nameof(SettingsModel.IsCalm) or nameof(SettingsModel.IsOnTop) or nameof(SettingsModel.Outfit))) return;
            RequestedThemeVariant = desk.Settings.IsNight ? ThemeVariant.Dark : ThemeVariant.Light;
            (taste.Night, taste.Calm, taste.OnTop, taste.Outfit) = (desk.Settings.IsNight, desk.Settings.IsCalm, desk.Settings.IsOnTop, desk.Settings.Outfit?.Id ?? taste.Outfit);
            taste.Save();
        };
        desk.GuideWasSeen += () => { taste.GuideSeen = true; taste.Save(); };
        desk.PropertyChanged += Changed;

        var main = new MainWindow(desk);
        life.MainWindow = main;
        main.Closing += async (_, e) =>
        {
            if (_over) return;
            e.Cancel = true;                 // first the back end lets go of everything
            _over = true;
            main.Hide();
            foreach (var window in (Window?[])[_confirm, _words, _ball]) window?.Close();
            await _backend.Stop();
            life.Shutdown();
        };
        main.Show();
        _backend.Start();
        if (checking) _ = new SelfCheck(desk, _backend, main, () => _ball, () => _words, places.Data).Run(life);
    }

    private void Changed(object? sender, PropertyChangedEventArgs e)
    {
        if (_over) return;
        var desk = _desk!;
        switch (e.PropertyName)
        {
            case nameof(DeskModel.IsBallOpen):
                _words?.Close();
                _words = null;
                _ball?.Close();
                _ball = null;
                if (desk.IsBallOpen) (_ball = new BallWindow(desk)).Show();
                Words();
                break;
            case nameof(DeskModel.IsStripOpen):
                _words?.Close();
                _words = null;
                Words();
                break;
            case nameof(DeskModel.Question):
                var old = _confirm;
                _confirm = null;
                old?.Close();                // answers no to its own question, which is over or already answered
                if (desk.Question is { } question) (_confirm = new ConfirmWindow(desk, question)).Show();
                break;
        }
    }

    private void Words()
    {
        if (_words is not null || _ball is null || !_desk!.IsStripOpen) return;      // without her there is nothing on the desktop
        _words = new BubbleWindow(_desk, _ball);
        _words.Show();
    }
}
