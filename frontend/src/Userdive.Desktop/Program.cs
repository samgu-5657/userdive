using System.ComponentModel;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Styling;
using Avalonia.Threading;
using Userdive.App.Controls;
using Userdive.App.Controls.Avatar;
using Userdive.App.Models;
using Userdive.Avatar3D;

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

    private static AppBuilder Build(bool checking) => AppBuilder.Configure(() => new DesktopApp(checking)).UsePlatformDetect();
}

/// <param name="checking">Opens everything against a back end that cannot act, looks whether it works, and ends with 0 or 1.</param>
internal sealed class DesktopApp(bool checking) : Application
{
    private PythonBackend? _backend;
    private DeskModel? _desk;
    private BallWindow? _ball;
    private StripWindow? _strip;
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
        var avatarRenderer = new MonoGameAvatarRenderer();        // the models lie beside the program, in every installation
        AvatarPipeline.Renderer3D = avatarRenderer;
        AvatarPipeline.Mode = AvatarModeNames.FromStorage(taste.AvatarMode);
        if (taste.Avatar is not null) AvatarPipeline.ApplyConfig(taste.Avatar);

        _backend = new PythonBackend(places, checking);
        var desk = _desk = new DeskModel(_backend, a => Dispatcher.UIThread.Post(a), taste.GuideSeen);
        (desk.Settings.IsNight, desk.Settings.IsCalm, desk.Settings.Outfit) = (taste.Night, taste.Calm, Wardrobe.Find(taste.Outfit));
        desk.Settings.AvatarMode = AvatarPipeline.Mode;
        desk.Settings.RefreshAvatarStatus();
        avatarRenderer.FrameReady += () => Dispatcher.UIThread.Post(desk.Settings.RefreshAvatarStatus, DispatcherPriority.Background);
        RequestedThemeVariant = taste.Night ? ThemeVariant.Dark : ThemeVariant.Light;
        desk.Settings.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName is not (nameof(SettingsModel.IsNight) or nameof(SettingsModel.IsCalm) or nameof(SettingsModel.Outfit)
                or nameof(SettingsModel.AvatarMode) or nameof(SettingsModel.AvatarModeLabel))) return;
            RequestedThemeVariant = desk.Settings.IsNight ? ThemeVariant.Dark : ThemeVariant.Light;
            (taste.Night, taste.Calm, taste.Outfit, taste.AvatarMode, taste.Avatar) = (
                desk.Settings.IsNight,
                desk.Settings.IsCalm,
                desk.Settings.Outfit?.Id ?? taste.Outfit,
                AvatarModeNames.ToStorage(AvatarPipeline.Mode),
                AvatarPipeline.Config);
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
            foreach (var window in (Window?[])[_confirm, _ball, _strip]) window?.Close();
            avatarRenderer.Dispose();
            await _backend.Stop();
            life.Shutdown();
        };
        main.Show();
        _backend.Start();
        if (checking) _ = new SelfCheck(desk, _backend, main, () => _ball, places.Data).Run(life);
    }

    private void Changed(object? sender, PropertyChangedEventArgs e)
    {
        if (_over) return;
        var desk = _desk!;
        switch (e.PropertyName)
        {
            case nameof(DeskModel.IsBallOpen):
                _ball?.Close();
                _ball = null;
                if (desk.IsBallOpen) (_ball = new BallWindow(desk)).Show();
                break;
            case nameof(DeskModel.IsStripOpen):
                _strip?.Close();
                _strip = null;
                if (desk.IsStripOpen) (_strip = new StripWindow(desk)).Show();
                break;
            case nameof(DeskModel.Question):
                var old = _confirm;
                _confirm = null;
                old?.Close();                // answers no to its own question, which is over or already answered
                if (desk.Question is { } question) (_confirm = new ConfirmWindow(desk, question)).Show();
                break;
        }
    }
}
