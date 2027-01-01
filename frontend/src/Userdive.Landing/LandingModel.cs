using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Userdive.App.Backend;
using Userdive.App.Models;

namespace Userdive.Landing;

public sealed record Mood(string Look, string Name, string Words);

public sealed record Offer(string System, string Title, string Kind, string Can, string First, IReadOnlyList<Download> Files, bool IsYours)
{
    public bool HasFiles => Files.Count > 0;
}

public sealed partial class LandingModel : ObservableObject
{
    public static readonly Mood[] AllMoods =
    [
        new("off", "待命", "麦克风关着"), new("listening", "在听", "声音越大，光圈越大"), new("thinking", "在想", "正在理解你的话"),
        new("acting", "在做", "这时先别碰鼠标"), new("paused", "停一半", "说“继续”接着做"), new("ask", "问你", "要你点头才做"),
        new("halted", "停手", "刚被你喊停"), new("speaking", "在读", "把结果读给你听"),
    ];

    /// <param name="system">windows | macos | linux | ""</param>
    public LandingModel(string system, Release? release, IReadOnlyList<Version> versions, Action<Action>? onMain = null)
    {
        Release = release;
        Versions = [.. versions.Take(4)];
        Offer Make(string id, string title, string kind, string can, string first) =>
            new(id, title, kind, can, first, release?.Files.Where(f => f.System == id).ToList() ?? [], id == system);
        Offers =
        [
            Make("windows", "Windows", "MSI", "全部功能：听、看、动手操作", "还没有签名，第一次安装时 Windows 会拦一下，做法见上面。"),
            Make("macos", "macOS", "DMG", "聊天和看计划，不动手操作", "没有签名。第一次打开被拦下时，到“系统设置 → 隐私与安全性”点“仍要打开”。"),
            Make("linux", "Linux", "AppImage", "聊天和看计划，不动手操作", "先给它执行权限：chmod +x，再双击。提示缺 FUSE 时，在终端里加上 --appimage-extract-and-run 运行。"),
        ];
        var yours = Offers.FirstOrDefault(o => o.IsYours);
        IsForWindows = yours is { System: "windows", HasFiles: true };
        DownloadWord = release is null ? "第一版正在打包" : yours is null ? "下载" : $"下载 {yours.Title} 版";
        DownloadAddress = yours is { Files: [var only] } ? only.Address : "";

        var back = new DemoBackend();
        Demo = new DeskModel(back, onMain ?? (a => a()), guideSeen: true);
        Demo.Settings.IsCalm = true;                                    // nothing on the page moves by itself: browsers are slow at it
        back.Start();
    }

    public Release? Release { get; }
    public IReadOnlyList<Version> Versions { get; }
    public IReadOnlyList<Offer> Offers { get; }
    public Mood[] Moods => AllMoods;
    public IReadOnlyList<ModelPick> Picks { get; } = ModelPick.Parse(Release.Read("picks.json")!);
    public Hint[] Hints => Hint.All;
    public DeskModel Demo { get; }
    public string DownloadWord { get; }
    /// <summary>The large button downloads at once: then a word about the warning of Windows stands beside it.</summary>
    public bool IsForWindows { get; }
    /// <summary>The file itself if there is exactly one for this visitor, else empty: then the button leads to the list.</summary>
    public string DownloadAddress { get; }
    public string VersionWord => Release is null ? "还没有发布版本，合并后第一个 v 标签会触发" : $"最新版本 {Release.Version}";
    public bool HasRelease => Release is not null;

    [ObservableProperty, NotifyPropertyChangedFor(nameof(Mood))] public partial int MoodIndex { get; set; }
    public Mood Mood => AllMoods[MoodIndex];

    [RelayCommand] private void NextMood() => MoodIndex = (MoodIndex + 1) % AllMoods.Length;
}
