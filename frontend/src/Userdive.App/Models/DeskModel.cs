using System.Collections.ObjectModel;
using System.Text.Json;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Userdive.App.Backend;

namespace Userdive.App.Models;

/// <summary>The state of the window. Turns events of the back end into properties and presses into orders.</summary>
public sealed partial class DeskModel : ObservableObject
{
    private const int LongestTalk = 300;
    private readonly IBackend _backend;
    private readonly Action<Action> _onMain;
    private bool _guideSeen;

    /// <param name="onMain">Runs something in the main thread.</param>
    public DeskModel(IBackend backend, Action<Action> onMain, bool guideSeen = false)
    {
        (_backend, _onMain, _guideSeen) = (backend, onMain, guideSeen);
        Settings = new SettingsModel(backend);
        backend.Said += e => _onMain(() => Take(e));
    }

    public SettingsModel Settings { get; }
    public ObservableCollection<Bubble> Talk { get; } = [];
    public ObservableCollection<ModelRow> Models { get; } = [];
    public ObservableCollection<ModelRow> Ears { get; } = [];
    public ObservableCollection<MemoryRow> Memories { get; } = [];
    public ObservableCollection<GuideStep> Guide { get; } = [];
    public string[] Ideas { get; } = ["打开记事本，写上明天下午三点开会，然后保存", "把网页上的会议时间抄到记事本里", "改成深色模式"];

    // ---------------------------------------------------------------- what is shown
    [ObservableProperty, NotifyPropertyChangedFor(nameof(IsHome), nameof(IsModels), nameof(IsMemory), nameof(IsSettings), nameof(IsGuide), nameof(PageWord))]
    public partial Page Page { get; set; }

    [ObservableProperty] public partial string Draft { get; set; } = "";
    [ObservableProperty]
    public partial string Mode { get; set; } = "";
    [ObservableProperty] public partial string Status { get; set; } = "正在叫醒后台…";
    [ObservableProperty, NotifyPropertyChangedFor(nameof(VoiceWord), nameof(VoiceTip))] public partial string Look { get; set; } = "thinking";
    [ObservableProperty, NotifyPropertyChangedFor(nameof(VoiceWord), nameof(VoiceTip))] public partial bool IsMicOn { get; set; }
    [ObservableProperty, NotifyPropertyChangedFor(nameof(VoiceTip))] public partial bool CanMic { get; set; }
    [ObservableProperty, NotifyPropertyChangedFor(nameof(CanHalt), nameof(PauseWord))] public partial bool IsBusy { get; set; }
    [ObservableProperty, NotifyPropertyChangedFor(nameof(CanHalt), nameof(PauseWord))] public partial bool CanGoOn { get; set; }
    [ObservableProperty] public partial bool HasTalk { get; set; }
    [ObservableProperty, NotifyPropertyChangedFor(nameof(HerTip))] public partial bool CanAct { get; set; } = true;
    [ObservableProperty] public partial string Fatal { get; set; } = "";
    [ObservableProperty] public partial string DataFolder { get; set; } = "";

    [ObservableProperty, NotifyPropertyChangedFor(nameof(ModelWord), nameof(IsAwake), nameof(SleepWord), nameof(SleepLine), nameof(SleepTip), nameof(IsModelReady), nameof(IsModelLoading), nameof(ShowsLoading), nameof(IsLoadingUnknown), nameof(CanSwitchModel))]
    public partial string ModelState { get; set; } = "off";
    /// <summary>How much of the model is loaded, 0 to 100.</summary>
    [ObservableProperty, NotifyPropertyChangedFor(nameof(ModelWord), nameof(LoadingWord), nameof(IsLoadingUnknown))] public partial double Loading { get; set; }
    /// <summary>What she is doing at this moment, and for how long already; empty while she does nothing.</summary>
    [ObservableProperty, NotifyPropertyChangedFor(nameof(IsDoing), nameof(ShowsLoading))] public partial string Doing { get; set; } = "";
    [ObservableProperty, NotifyPropertyChangedFor(nameof(DoingFor))] public partial int DoingSeconds { get; set; }
    [ObservableProperty] public partial string ModelName { get; set; } = "";
    [ObservableProperty] public partial string ModelTrouble { get; set; } = "";
    [ObservableProperty] public partial string UsingTitle { get; set; } = "还没有选模型";
    [ObservableProperty] public partial string UsingDetail { get; set; } = "";
    [ObservableProperty, NotifyPropertyChangedFor(nameof(HasCard))] public partial string CardName { get; set; } = "";
    [ObservableProperty] public partial string CardMemory { get; set; } = "";
    [ObservableProperty] public partial string CardWords { get; set; } = "";
    [ObservableProperty] public partial string CardProgram { get; set; } = "";
    [ObservableProperty] public partial string CardAdvice { get; set; } = "";
    [ObservableProperty, NotifyPropertyChangedFor(nameof(IsCardMeasured))] public partial double CardUsed { get; set; }
    /// <summary>Windows says how much of its memory is in use. A card always holds something, so nothing means unknown.</summary>
    public bool IsCardMeasured => CardUsed > 0;
    /// <summary>The graphics card was recognised.</summary>
    public bool HasCard => CardName.Length > 0;
    [ObservableProperty] public partial string Layers { get; set; } = "";
    [ObservableProperty] public partial string LayersHint { get; set; } = "";
    [ObservableProperty] public partial string ModelLine { get; set; } = "";
    [ObservableProperty] public partial string ModelHow { get; set; } = "";
    [ObservableProperty] public partial bool HasModels { get; set; }

    /// <summary>The models that listen. Only where the back end reports them: on Windows.</summary>
    [ObservableProperty] public partial bool CanHear { get; set; }
    [ObservableProperty] public partial string EarTitle { get; set; } = "";
    [ObservableProperty] public partial string EarDetail { get; set; } = "";
    [ObservableProperty] public partial string EarLine { get; set; } = "";
    [ObservableProperty] public partial string EarHow { get; set; } = "";
    [ObservableProperty] public partial bool HasMemories { get; set; }

    [ObservableProperty, NotifyPropertyChangedFor(nameof(HerWord), nameof(HerTip))] public partial bool IsBallOpen { get; set; }
    [ObservableProperty] public partial int BallSize { get; set; } = 66;
    [ObservableProperty] public partial int Loud { get; set; }
    [ObservableProperty] public partial bool BallLetsThrough { get; set; }
    [ObservableProperty] public partial bool IsStripOpen { get; set; }
    [ObservableProperty] public partial string StripBadge { get; set; } = "";
    [ObservableProperty, NotifyPropertyChangedFor(nameof(HasHeard))] public partial string StripText { get; set; } = "";
    /// <summary>The last thing the user said, until its answer has been read and something new is said.</summary>
    [ObservableProperty, NotifyPropertyChangedFor(nameof(HasHeard))] public partial string Heard { get; set; } = "";
    [ObservableProperty] public partial string StripLook { get; set; } = "off";
    [ObservableProperty] public partial Question? Question { get; set; }
    [ObservableProperty, NotifyPropertyChangedFor(nameof(GuideWord), nameof(GuidePart), nameof(IsGuideDone))] public partial int GuideDone { get; set; }

    /// <summary>Not while the line below says the very same.</summary>
    public bool HasHeard => Heard != "" && !(StripText != "" && Heard.StartsWith(StripText.TrimEnd('…'), StringComparison.Ordinal));
    private bool _answered;

    public int[] BallAt { get; private set; } = [];

    public bool IsHome => Page == Page.Home;
    public bool IsModels => Page == Page.Models;
    public bool IsMemory => Page == Page.Memory;
    public bool IsSettings => Page == Page.Settings;
    public bool IsGuide => Page == Page.Guide;
    public string PageWord => Page switch { Page.Models => "模型", Page.Memory => "记忆", Page.Settings => "设置", Page.Guide => "指南", _ => "主页" };
    public string HerWord => IsBallOpen ? "收起澪汐" : "打开澪汐";
    public string HerTip => !CanAct ? "悬浮的澪汐只支持 Windows，这里可以直接打字" : IsBallOpen ? "让她从桌面上回来" : "她会来到桌面上。点她一下，就可以开始说话";
    /// <summary>The microphone in words. As long as it is on, this switches it off, also while she reads something aloud.</summary>
    public string VoiceWord => IsMicOn ? "关闭语音" : Look == "speaking" ? "停止朗读" : "打开语音";
    public string VoiceTip => !CanMic ? "先点“打开澪汐”，或写一句话，就可以开语音了" : IsMicOn ? "点一下，她就不听、也不念了，语音识别模型也一起退出" : Look == "speaking" ? "她正在念，点一下就不念了" : "点一下，载入语音识别（约两秒），她就开始听你说话";
    public bool CanHalt => IsBusy || CanGoOn;
    public string PauseWord => CanGoOn ? "继续" : "暂停";
    public bool IsModelReady => ModelState is "ready" or "foreign";
    public bool IsModelLoading => ModelState == "starting";
    /// <summary>The wide bar on the home page. It stands where otherwise is written what she does.</summary>
    public bool ShowsLoading => IsModelLoading && !IsDoing;
    /// <summary>Nothing is measured yet, or the last bit that cannot be measured: then the bar only moves.</summary>
    public bool IsLoadingUnknown => IsModelLoading && Loading is < 1 or >= 95;
    public string LoadingWord => Loading >= 95 ? "马上就好" : Loading < 1 ? "准备中" : $"{Loading:0}%";
    public bool IsDoing => Doing != "";
    public string DoingFor => DoingSeconds > 0 ? $"{DoingSeconds} 秒" : "";
    public bool CanSwitchModel => ModelState != "foreign";
    /// <summary>The large button with the shell: everything off, or her model on again.</summary>
    public bool IsAwake => ModelState is "ready" or "foreign" or "starting";
    public string SleepWord => ModelState switch { "ready" or "foreign" => "让澪汐休息", "starting" => "先不叫醒", _ => "叫醒澪汐" };
    public string SleepLine => ModelState switch { "ready" => "关闭语言模型", "foreign" => "关闭语音", "starting" => "取消载入", _ => "启动语言模型" };
    public string SleepTip => ModelState switch
    {
        "ready" => "语言模型、语音和桌面上的她一起关掉；正在做的事也会停下", "foreign" => "语音和桌面上的她会关掉。语言模型是别的窗口启动的，要在那边关",
        "starting" => "不再载入语言模型", _ => "载入语言模型，她就能回答和做事了",
    };
    public string ModelWord => ModelState switch
    {
        "ready" => "已就绪", "starting" => Loading >= 95 ? "马上就好" : $"正在载入 {Loading:0}%", "failed" => "启动失败", "foreign" => "由别的窗口启动", _ => "没有启动",
    };
    public bool IsGuideDone => Guide.Count > 0 && Guide.All(s => s.IsDone || !s.IsNeeded);
    public double GuidePart => Guide.Count == 0 ? 0 : 100.0 * GuideDone / Guide.Count;
    public string GuideWord => IsGuideDone ? "必需的都齐了，可以开始用了" : $"已经好了 {GuideDone} / {Guide.Count} 件";

    /// <summary>The window is asked to become small, to show itself, or to put the cursor into the line for typing.</summary>
    public event Action<string>? WindowAsked;
    public event Action<string>? FolderAsked;
    public event Action? GuideWasSeen;

    // ---------------------------------------------------------------- orders
    [RelayCommand] private void Open(Page page)
    {
        if (Page == Page.Guide && page != Page.Guide) SeeGuide();
        Page = page;
        if (page == Page.Models) _backend.Order("refresh_models");
        if (page == Page.Memory) _backend.Order("memory");
        if (page == Page.Guide) _backend.Order("refresh_models");
    }

    /// <summary>The large pearl. She comes to the desktop ready to be spoken to, or goes home again.</summary>
    [RelayCommand] private void OpenHer()
    {
        if (IsBallOpen) _backend.Order("ball"); else _backend.Order("choose", "voice");
    }

    [RelayCommand] private void Send()
    {
        var text = Draft.Trim();
        if (text == "") return;
        _backend.Order("typed", text);
        Draft = "";
    }

    [RelayCommand] private void Use(string idea)
    {
        Draft = idea;
        WindowAsked?.Invoke("type");
    }

    [RelayCommand] private void SwitchVoice() => _backend.Order(IsMicOn ? "voice_off" : "mic");
    [RelayCommand] private void Sleep() => _backend.Order(IsAwake ? "sleep" : "model");
    [RelayCommand] private void Do(string order) => _backend.Order(order);
    [RelayCommand] private void UseModel(ModelRow row) => _backend.Order("use_file", row.Path);
    [RelayCommand] private void UseEar(ModelRow row) => _backend.Order("use_speech", row.Path);
    [RelayCommand] private void SetLayers() => _backend.Order("set_layers", Layers);
    [RelayCommand] private void Forget(MemoryRow row) => _backend.Order("forget", row.Table, row.Name);
    [RelayCommand] private void PressBall(string what) => _backend.Order("ball_pressed", what);

    public void UseFile(string path) => _backend.Order("use_file", path);
    public void MoveBall(int x, int y) => _backend.Order("ball_moved", x, y);

    public void Answer(Question question, bool yes)
    {
        _backend.Order("answer", question.Id, yes);
        if (Question == question) Question = null;
    }

    private void SeeGuide()
    {
        if (_guideSeen) return;
        _guideSeen = true;
        GuideWasSeen?.Invoke();
    }

    // ---------------------------------------------------------------- events
    public void Take(JsonElement e)
    {
        switch (e.Text("event"))
        {
            case "hello":
                CanAct = e.Yes("can_act");
                DataFolder = e.Text("data");
                if (e.TryGetProperty("settings", out var values)) Settings.Take(values);
                if (e.TryGetProperty("choices", out var choices)) Settings.TakeChoices(choices);
                Settings.CanAct = CanAct;
                break;
            case "write":
                Write(e.Text("kind"), e.Text("text"));
                break;
            case "state":
                Mode = e.Text("mode");
                Status = e.Text("text");
                IsMicOn = e.Yes("mic");
                CanMic = e.Yes("can_mic") && CanAct;
                IsBusy = e.Yes("busy");
                CanGoOn = e.Yes("go_on");
                IsBallOpen = e.Yes("ball");
                break;
            case "face":
                Look = e.Text("look");
                break;
            case "model":
                ModelState = e.Text("state");
                ModelName = e.Text("name");
                ModelTrouble = ModelState == "foreign" ? "" : e.Text("message");
                break;
            case "loading":
                Loading = e.TryGetProperty("part", out var part) && part.TryGetDouble(out var loaded) ? Math.Clamp(loaded, 0, 1) * 100 : 0;
                break;
            case "doing":
                (Doing, DoingSeconds) = (e.Text("text"), e.Number("seconds"));
                break;
            case "models":
                TakeModels(e);
                break;
            case "card":
                (CardName, CardMemory, CardWords, CardProgram, CardAdvice) = (e.Text("name"), e.Text("memory"), e.Text("words"), e.Text("program"), e.Text("advice"));
                CardUsed = e.TryGetProperty("part", out var share) && share.TryGetDouble(out var used) ? used : 0;
                break;
            case "speech":
                TakeEars(e);
                break;
            case "model_line":
                ModelLine = e.Text("text");
                break;
            case "memory":
                Fill(Memories, e.List("rows").Select(r => new MemoryRow(r.Text("table"), r.Text("name"), r.Text("text"))));
                HasMemories = Memories.Count > 0;
                break;
            case "setting":
                Settings.TakeOne(e.Text("name"), e.GetProperty("value"));
                break;
            case "setting_line":
                Settings.Say(e.Text("text"), e.Yes("good"));
                break;
            case "guide":
                TakeGuide(e);
                break;
            case "ball":
                BallSize = e.Number("size", 66) is > 0 and var size ? size : BallSize;
                BallAt = [.. e.List("at").Where(v => v.TryGetInt32(out _)).Select(v => v.GetInt32())];
                IsBallOpen = e.Yes("open");
                break;
            case "ball_state":
                Loud = e.Number("loud");
                BallLetsThrough = e.Yes("through");
                break;
            case "strip":
                (StripBadge, StripText, StripLook) = (e.Text("badge"), e.Text("text"), e.Text("look"));
                // After the work comes one line with the result, and it still belongs to what was said; the next one is a new sentence.
                if (StripLook != "listening") _answered = false;
                else if (_answered) Heard = "";
                else _answered = true;
                IsStripOpen = e.Yes("open");
                if (!IsStripOpen) Heard = "";
                break;
            case "confirm":
                Question = new Question(e.Number("id"), e.Text("action"), e.Text("window"), e.Text("reason"), e.Number("seconds", 30));
                break;
            case "confirm_over":
                if (Question?.Id == e.Number("id")) Question = null;
                break;
            case "window":
                WindowAsked?.Invoke(e.Text("to"));
                break;
            case "open_folder":
                FolderAsked?.Invoke(e.Text("path"));
                break;
            case "trouble":
                Write("bad", e.Text("text"));
                break;
            case "fatal":
                (Fatal, Look, Status) = (e.Text("text"), "gone", "后台没有在运行");
                break;
        }
    }

    private void Write(string kind, string text)
    {
        if (kind == "you" && text.StartsWith("你：", StringComparison.Ordinal)) text = text[2..];
        if (kind == "you") (Heard, _answered) = (text, false);
        Talk.Add(new Bubble(kind, text));
        while (Talk.Count > LongestTalk) Talk.RemoveAt(0);
        HasTalk = HasTalk || kind is "you" or "result" or "bad";
    }

    private void TakeModels(JsonElement e)
    {
        Fill(Models, e.List("rows").Select(r => new ModelRow(r.Text("title"), r.Text("detail"), r.Text("path"), r.Yes("using"), r.Yes("usable"))));
        HasModels = Models.Count > 0;
        ModelHow = e.Text("how");
        var has = e.TryGetProperty("using", out var u) && u.ValueKind == JsonValueKind.Object;
        UsingTitle = has ? u.Text("title") : "还没有选模型";
        UsingDetail = has ? u.Text("detail") : "";
        Layers = has ? u.Text("layers") : "";
        LayersHint = has ? u.Text("layers_hint") : "";
    }

    private void TakeEars(JsonElement e)
    {
        Fill(Ears, e.List("rows").Select(r => new ModelRow(r.Text("title"), r.Text("detail"), r.Text("path"), r.Yes("using"), r.Yes("usable"))));
        CanHear = true;
        var has = e.TryGetProperty("using", out var u) && u.ValueKind == JsonValueKind.Object;
        EarTitle = has ? u.Text("title") : "还没有听写模型";
        EarDetail = has ? $"{u.Text("detail")}\n{u.Text("stop")}" : "没有它也能打字。“指南”里有下载地址。";
        EarLine = e.Text("line");
        EarHow = $"换听写模型：把下载的压缩包解压，整个文件夹放进 {e.Text("folder")}，点“刷新”，再点它后面的“使用”。要选边说边出字的（名字里常有 streaming）。";
    }

    private void TakeGuide(JsonElement e)
    {
        Fill(Guide, e.List("steps").Select((s, i) => new GuideStep(i + 1, s.Text("id"), s.Text("title"), s.Text("words"), s.Text("link"), s.Text("where"),
                                                                  s.Yes("done"), s.Yes("needed"),
                                                                  [.. s.List("files").Select(f => new GuideFile(f.Text("of"), f.Text("name"), f.Text("size"), f.Text("link"), f.Text("note")))])));
        GuideDone = -1;                      // so that everything that depends on it is read again
        GuideDone = Guide.Count(s => s.IsDone);
        if (!_guideSeen && !IsGuideDone && Page == Page.Home && !HasTalk)
            Page = Page.Guide;               // the very first start: say what is missing instead of failing later
    }

    private static void Fill<T>(ObservableCollection<T> list, IEnumerable<T> rows)
    {
        var fresh = rows.ToList();
        if (fresh.SequenceEqual(list)) return;
        list.Clear();
        foreach (var row in fresh) list.Add(row);
    }
}
