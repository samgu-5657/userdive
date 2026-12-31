using System.Text.Json;

namespace Userdive.Landing;

/// <summary>One file of a model on Hugging Face. Note: what to do with it after the download.</summary>
public sealed record ModelPart(string Name, string Size, string Address, string Note);

/// <summary>Which big model for how much graphics memory: src/app/picks.json, the same list from which the program recommends.</summary>
public sealed record ModelPick(string Card, string Title, string Size, string Note, string Page, IReadOnlyList<ModelPart> Files)
{
    public static IReadOnlyList<ModelPick> Parse(string json)
    {
        static string Gb(long size) => FormattableString.Invariant($"{size / 1e9:0.0} GB");
        static string Text(JsonElement e, string name) => e.TryGetProperty(name, out var v) ? v.GetString() ?? "" : "";
        static ModelPart Part(JsonElement f, string what)
        {
            string page = Text(f, "page"), path = Text(f, "path"), other = Text(f, "save_as");
            return new(path[(path.LastIndexOf('/') + 1)..], Gb(f.GetProperty("size").GetInt64()), $"{page}/resolve/main/{path}?download=true",
                       other.Length > 0 ? $"下载后改名为 {other}，和上面那个放在一起" : what);
        }
        using var all = JsonDocument.Parse(json);
        var picks = new List<ModelPick>();
        foreach (var p in all.RootElement.GetProperty("picks").EnumerateArray())
        {
            var files = p.GetProperty("files").EnumerateArray().ToList();
            var disk = p.TryGetProperty("on_disk", out var d) ? $"，其中 {Gb(d.GetInt64())} 留在硬盘上，不占显存" : "";
            picks.Add(new(Text(p, "card"), Text(p, "title"), $"模型 {Gb(files.Sum(f => f.GetProperty("size").GetInt64()))}{disk}", Text(p, "note"),
                          Text(p.GetProperty("eyes"), "page"), [.. files.Select(f => Part(f, "")), Part(p.GetProperty("eyes"), "视觉文件，看图要用")]));
        }
        return picks;
    }
}

/// <summary>How to choose a model oneself.</summary>
public sealed record Hint(int Number, string Title, string Words)
{
    public static readonly Hint[] All =
    [
        new(1, "搜名字，加上 GGUF", "澪汐只认 .gguf 文件。在 Hugging Face 上方搜“模型名 GGUF”，点进去看“Files”那一页，文件和大小都在那里。"),
        new(2, "先算放不放得下", "模型文件、视觉文件，再加约 4 GB，不超过你的显存，就能整个放进显卡。大概是：8 GB 显存选 3 GB 左右的模型，12 GB 选 7 GB 以内，16 GB 选 11 GB 以内。放不下也能用，只是会慢。"),
        new(3, "看名字里的 Q", "Q 后面的数字是压缩到几位。数字越大越接近原版，文件也越大。Q8 到 Q4 一般差别不大，拿不准就选 Q4_K_M。普通的 Q3、Q2 容易明显变笨；也有混合压法做得好的 Q3，要看作者有没有公布和原版的对比。"),
        new(4, "要看图，再下 mmproj", "名字里有 mmproj 的是视觉文件，一般就在同一页，要和模型配套。没有它，澪汐能聊天，但看不了屏幕上的图。"),
        new(5, "分成几份的，都要下", "文件名里有 00001-of-00002，就是分成了两份。每一份都要下载，放在同一个文件夹里。"),
        new(6, "看是谁传的", "优先选模型原作者，或者下载量大、写清楚怎么压缩的。再看一眼许可证。名字里有 uncensored 或 abliterated 的，是别人改过的，和原版不一样。"),
        new(7, "放好以后试一试", "放进“桌面\\rocm\\models”，在澪汐的“模型”页点“刷新”，再点“使用”和“试一试这个模型”。它会出 7 句指令和 4 道看图题。刚出的模型打不开，多半是模型程序 llama.cpp 要换新版。"),
    ];
}
