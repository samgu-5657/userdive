namespace Userdive.App.Models;

/// <summary>One line of the conversation. Kind: you | result | hint | bad.</summary>
public sealed record Bubble(string Kind, string Text)
{
    public bool IsYou => Kind == "you";
    public bool IsResult => Kind == "result";
    public bool IsHint => Kind == "hint";
    public bool IsBad => Kind == "bad";
}

public sealed record ModelRow(string Title, string Detail, string Path, bool IsUsing, bool IsUsable)
{
    public bool CanChoose => IsUsable && !IsUsing;
}

public sealed record MemoryRow(string Table, string Name, string Text);

public sealed record GuideStep(int Number, string Id, string Title, string Words, string Link, string Where, bool IsDone, bool IsNeeded)
{
    public string Need => IsDone ? "好了" : IsNeeded ? "必需" : "可选";
}

public sealed record Question(int Id, string Action, string Window, string Reason, int Seconds);

public enum Page { Home, Models, Memory, Settings, Guide }
