using Avalonia;
using Avalonia.Headless;
using Avalonia.Styling;

[assembly: AvaloniaTestApplication(typeof(Userdive.Tests.TestApp))]

namespace Userdive.Tests;

/// <summary>The real theme and the real drawing, without a screen.</summary>
public sealed class TestApp : Application
{
    public override void Initialize()
    {
        Styles.Add(new Userdive.App.Theme());
        RequestedThemeVariant = ThemeVariant.Light;
    }

    public static AppBuilder BuildAvaloniaApp() => AppBuilder.Configure<TestApp>()
        .UseSkia().UseHeadless(new AvaloniaHeadlessPlatformOptions { UseHeadlessDrawing = false });
}
