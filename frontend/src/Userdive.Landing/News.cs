using System.Text.Json;
using System.Text.RegularExpressions;
using Userdive.App.Backend;

namespace Userdive.Landing;

public sealed record Change(string Kind, string Text);

public sealed record Version(string Name, string Date, IReadOnlyList<Change> Changes)
{
    public bool IsComing => Date == "";
    public string Title => IsComing ? "下一版" : Name;
}

/// <summary>CHANGELOG.md as the page shows it. packaging/changelog.py reads the same file for the releases.</summary>
public static partial class Changelog
{
    public static IReadOnlyList<Version> Parse(string text)
    {
        var versions = new List<Version>();
        List<Change>? changes = null;
        var kind = "";
        foreach (var raw in text.Split('\n'))
        {
            var line = raw.TrimEnd();
            if (Head().Match(line) is { Success: true } head)
            {
                changes = [];
                versions.Add(new Version(head.Groups[1].Value, head.Groups[2].Value, changes));
                kind = "";
            }
            else if (line.StartsWith("### ", StringComparison.Ordinal)) kind = line[4..].Trim();
            else if (line.StartsWith("- ", StringComparison.Ordinal)) changes?.Add(new Change(kind, Plain(line[2..])));
            else if (line.StartsWith("  ", StringComparison.Ordinal) && changes is [.., var last]) changes[^1] = last with { Text = last.Text + Plain(line.Trim()) };
        }
        return [.. versions.Where(v => v.Changes.Count > 0)];
    }

    private static string Plain(string text) => Marks().Replace(Link().Replace(text, "$1"), "");

    [GeneratedRegex(@"^## \[([^\]]+)\](?: - (\d{4}-\d{2}-\d{2}))?$")] private static partial Regex Head();
    [GeneratedRegex(@"\[([^\]]+)\]\([^)]*\)")] private static partial Regex Link();
    [GeneratedRegex(@"\*\*|`")] private static partial Regex Marks();
}

/// <summary>One file to download. System: windows | macos | linux.</summary>
public sealed record Download(string System, string Name, string Address, long Size)
{
    public string Megabytes => $"{Size / 1048576.0:F0} MB";
}

public sealed record Release(string Version, IReadOnlyList<Download> Files)
{
    public const string Home = "https://github.com/samgu-5657/userdive";
    public const string All = Home + "/releases";

    /// <summary>What packaging/release_info.py wrote down; null as long as nothing was released.</summary>
    public static Release? Parse(string json)
    {
        using var read = JsonDocument.Parse(json);
        var files = read.RootElement.List("files")
            .Select(f => new Download(f.Text("system"), f.Text("name"), f.Text("address"), f.Number("size")))
            .Where(f => f.Address.StartsWith(Home + "/", StringComparison.Ordinal)).ToList();
        var version = read.RootElement.Text("version");
        return version == "" || files.Count == 0 ? null : new Release(version, files);
    }

    public static string? Read(string name)
    {
        using var stream = typeof(Release).Assembly.GetManifestResourceStream(name);
        return stream is null ? null : new StreamReader(stream).ReadToEnd();
    }
}
