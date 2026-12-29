using Avalonia;
using Avalonia.Controls;
using Avalonia.Headless.XUnit;
using Avalonia.Media.Imaging;
using Avalonia.Platform;
using Avalonia.Threading;
using Userdive.App.Controls;

namespace Userdive.Tests;

public class FigureTests : IDisposable
{
    private readonly Func<string, Stream?> _before = Figure.Open;

    public FigureTests() => Figure.Forget();

    public void Dispose()
    {
        Figure.Open = _before;
        Figure.Forget();
    }

    private static Stream Picture()
    {
        var stream = new MemoryStream();
        using (var bitmap = new WriteableBitmap(new PixelSize(8, 16), new Vector(96, 96), PixelFormat.Bgra8888)) bitmap.Save(stream, new PngBitmapEncoderOptions());
        stream.Position = 0;
        return stream;
    }

    private static (Window, Figure) Show(string look)
    {
        var figure = new Figure { Look = look, IsCalm = true, Part = "full" };
        var window = new Window { Width = 200, Height = 300, Content = figure };
        window.Show();
        Dispatcher.UIThread.RunJobs();
        return (window, figure);
    }

    [AvaloniaFact]
    public void Without_pictures_the_small_diver_stands_in()
    {
        Figure.Open = _ => null;
        var (window, figure) = Show("thinking");
        Assert.Equal("thinking", Assert.IsType<Sprite>(Assert.Single(figure.Children)).Look);
        figure.Look = "ask";
        Assert.Equal("ask", ((Sprite)figure.Children[0]).Look);
        window.Close();
    }

    [AvaloniaFact]
    public void Every_mood_shows_its_picture_or_the_quiet_one()
    {
        var asked = new List<string>();
        Figure.Open = name => { asked.Add(name); return name is "full-off" or "full-ask" ? Picture() : null; };
        var (window, figure) = Show("off");
        var quiet = Assert.IsType<Image>(Assert.Single(figure.Children)).Source;
        figure.Look = "ask";
        Assert.NotSame(quiet, ((Image)figure.Children[^1]).Source);
        figure.Look = "speaking";                                            // has none
        Assert.Same(quiet, ((Image)figure.Children[^1]).Source);
        Assert.Equal(asked.Count, asked.Distinct().Count());                 // each is read once
        window.Close();
    }
}
