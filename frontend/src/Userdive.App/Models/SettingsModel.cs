using System.ComponentModel;
using System.Text.Json;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Userdive.App.Backend;
using Userdive.App.Controls;

namespace Userdive.App.Models;

/// <summary>Settings of the back end. Switches and choices are sent at once, texts when "保存" is pressed.</summary>
public sealed partial class SettingsModel(IBackend backend) : ObservableObject
{
    private bool _taking;

    [ObservableProperty] public partial bool StartModel { get; set; }
    [ObservableProperty, NotifyPropertyChangedFor(nameof(StripTip))] public partial bool Strip { get; set; }
    [ObservableProperty, NotifyPropertyChangedFor(nameof(SpeakTip))] public partial bool Speak { get; set; }
    [ObservableProperty] public partial bool Remember { get; set; }
    [ObservableProperty] public partial string? Ball { get; set; }
    [ObservableProperty] public partial string? SpeakRate { get; set; }
    [ObservableProperty] public partial string? Voice { get; set; }
    [ObservableProperty] public partial string? Engine { get; set; }
    [ObservableProperty] public partial string TalkKey { get; set; } = "";
    [ObservableProperty] public partial string NotesFolder { get; set; } = "";
    [ObservableProperty] public partial string ServerFolder { get; set; } = "";
    [ObservableProperty] public partial string[] Balls { get; set; } = [];
    [ObservableProperty] public partial string[] Rates { get; set; } = [];
    [ObservableProperty] public partial string[] Voices { get; set; } = [];
    [ObservableProperty] public partial string[] Engines { get; set; } = [];
    [ObservableProperty] public partial string Line { get; set; } = "";
    [ObservableProperty] public partial bool IsLineGood { get; set; } = true;
    [ObservableProperty] public partial bool CanAct { get; set; } = true;

    // Only the front end's own; kept by it.
    [ObservableProperty] public partial bool IsNight { get; set; }
    [ObservableProperty] public partial bool IsCalm { get; set; }
    [ObservableProperty] public partial Outfit Outfit { get; set; } = Wardrobe.Worn;
    /// <summary>She and her bubble stay above all other windows. If not, a window that is opened may cover them.</summary>
    [ObservableProperty, NotifyPropertyChangedFor(nameof(OnTopTip))] public partial bool IsOnTop { get; set; } = true;
    public Outfit[] Outfits => Wardrobe.All;
    public bool HasOutfits => Outfits.Length > 1;

    // What the switches on the home page say when the mouse rests on them.
    public string SpeakTip => Speak ? "语音播报：开着，点一下关掉" : "语音播报：关着，点一下打开";
    public string StripTip => Strip ? "悬浮气泡的文字：开着，点一下关掉" : "悬浮气泡的文字：关着，点一下打开";
    public string OnTopTip => IsOnTop ? "头像和气泡：总在最前面，点一下取消" : "头像和气泡：会被别的窗口盖住，点一下置顶";

    [RelayCommand]
    private void Flip(string name)
    {
        switch (name)
        {
            case "speak": Speak = !Speak; break;
            case "strip": Strip = !Strip; break;
            case "on_top": IsOnTop = !IsOnTop; break;
        }
    }

    partial void OnOutfitChanged(Outfit value)
    {
        if (value is not null) Wardrobe.Worn = value;           // a list that is being filled has no choice for a moment
    }

    protected override void OnPropertyChanged(PropertyChangedEventArgs e)
    {
        base.OnPropertyChanged(e);
        if (_taking) return;
        switch (e.PropertyName)
        {
            case nameof(StartModel): backend.Order("change", "start_model", StartModel); break;
            case nameof(Strip): backend.Order("change", "strip", Strip); break;
            case nameof(Speak): backend.Order("change", "speak", Speak); break;
            case nameof(Remember): backend.Order("change", "remember", Remember); break;
            case nameof(Ball) when Ball is { } v: backend.Order("change", "ball", v); break;
            case nameof(SpeakRate) when SpeakRate is { } v: backend.Order("change", "speak_rate", v); break;
            case nameof(Voice) when Voice is { } v: backend.Order("change", "voice", v); break;
            case nameof(Engine) when Engine is { } v: backend.Order("change", "engine", v); break;
        }
    }

    [RelayCommand] private void Save(string name) => backend.Order("change", name, name switch
    {
        "talk_key" => TalkKey, "notes_folder" => NotesFolder, _ => ServerFolder,
    });

    public void TakeChoices(JsonElement e) => Quietly(() =>
        (Engines, Balls, Rates, Voices) = ([.. e.Texts("engine")], [.. e.Texts("ball")], [.. e.Texts("speak_rate")], [.. e.Texts("voice")]));

    public void Take(JsonElement values)
    {
        foreach (var v in values.EnumerateObject()) TakeOne(v.Name, v.Value);
    }

    public void TakeOne(string name, JsonElement value) => Quietly(() =>
    {
        var yes = value.ValueKind == JsonValueKind.True;
        var text = value.ValueKind == JsonValueKind.String ? value.GetString()! : "";
        switch (name)
        {
            case "start_model": StartModel = yes; break;
            case "strip": Strip = yes; break;
            case "speak": Speak = yes; break;
            case "remember": Remember = yes; break;
            case "ball": Ball = text; break;
            case "speak_rate": SpeakRate = text; break;
            case "voice": Voice = text; break;
            case "engine": Engine = text; break;
            case "talk_key": TalkKey = text; break;
            case "notes_folder": NotesFolder = text; break;
            case "server_folder": ServerFolder = text; break;
        }
    });

    public void Say(string text, bool good) => (Line, IsLineGood) = (text, good);

    private void Quietly(Action change)
    {
        _taking = true;
        try { change(); } finally { _taking = false; }
    }
}
