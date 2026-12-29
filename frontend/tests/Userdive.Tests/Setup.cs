using Avalonia;
using Avalonia.Headless;
using Avalonia.Markup.Xaml.Styling;
using Avalonia.Styling;

[assembly: AvaloniaTestApplication(typeof(Userdive.Tests.TestApp))]

namespace Userdive.Tests;

/// <summary>The real theme and the real drawing, without a screen.</summary>
public sealed class TestApp : Application
{
    public override void Initialize()
    {
        Styles.Add(new StyleInclude(new Uri("avares://Userdive.App/")) { Source = new Uri("avares://Userdive.App/Theme.axaml") });
        RequestedThemeVariant = ThemeVariant.Light;
    }

    public static AppBuilder BuildAvaloniaApp() => AppBuilder.Configure<TestApp>()
        .UseSkia().UseHeadless(new AvaloniaHeadlessPlatformOptions { UseHeadlessDrawing = false });
}
