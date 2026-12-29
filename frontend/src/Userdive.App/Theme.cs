using Avalonia.Markup.Xaml;
using Avalonia.Styling;

namespace Userdive.App;

/// <summary>Colours, words and buttons. A class of its own, so that it survives the trimming of the web page.</summary>
public partial class Theme : Styles
{
    public Theme() => AvaloniaXamlLoader.Load(this);
}
