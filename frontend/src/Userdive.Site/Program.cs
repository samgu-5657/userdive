using System.Runtime.InteropServices.JavaScript;
using System.Runtime.Versioning;
using Avalonia;
using Avalonia.Browser;
using Avalonia.Controls;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Threading;
using Userdive.App.Controls;
using Userdive.Landing;

[assembly: SupportedOSPlatform("browser")]

namespace Userdive.Site;

internal static partial class Program
{
    private static Task Main() => AppBuilder.Configure<SiteApp>().StartBrowserAppAsync("out");

    /// <summary>windows | macos | linux | "" as the browser tells; it stays in the browser.</summary>
    [JSImport("globalThis.userdive.system")] internal static partial string VisitorSystem();
    [JSImport("globalThis.userdive.calm")] internal static partial bool WantsCalm();
    /// <summary>What stands after the # in the address.</summary>
    [JSImport("globalThis.userdive.part")] internal static partial string Part();
    [JSImport("globalThis.userdive.ready")] internal static partial void Ready();
}

internal sealed class SiteApp : Application
{
    public override void Initialize() =>
        Styles.Add(new Userdive.App.Theme());

    public override void OnFrameworkInitializationCompleted()
    {
        if (ApplicationLifetime is ISingleViewApplicationLifetime life)
        {
            var release = Release.Read("release.json") is { } json ? Release.Parse(json) : null;
            var model = new LandingModel(Program.VisitorSystem(), release, Changelog.Parse(Release.Read("CHANGELOG.md") ?? ""),
                                         a => Dispatcher.UIThread.Post(a));
            var view = new LandingView { DataContext = model };
            if (Program.WantsCalm())
            {
                view.SetValue(Figure.IsCalmProperty, true);
                model.Demo.Settings.IsCalm = true;
            }
            view.Loaded += (_, _) =>
            {
                view.Show(Program.Part());
                Program.Ready();
            };
            life.MainView = view;
        }
        base.OnFrameworkInitializationCompleted();
    }
}
