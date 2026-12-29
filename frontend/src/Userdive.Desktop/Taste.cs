using System.Text.Json;

namespace Userdive.Desktop;

/// <summary>What only the front end needs to remember: colours, calm, and whether the guide was seen.</summary>
public sealed class Taste(string file)
{
    public bool Night { get; set; }
    public bool Calm { get; set; }
    public bool GuideSeen { get; set; }

    public static Taste Load(string file)
    {
        var taste = new Taste(file);
        try
        {
            using var json = JsonDocument.Parse(File.ReadAllBytes(file));
            bool Is(string name) => json.RootElement.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.True;
            (taste.Night, taste.Calm, taste.GuideSeen) = (Is("night"), Is("calm"), Is("guide_seen"));
        }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException or InvalidOperationException) { }
        return taste;
    }

    public void Save()
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(file)!);
            using var stream = File.Create(file);
            using var w = new Utf8JsonWriter(stream, new JsonWriterOptions { Indented = true });
            w.WriteStartObject();
            w.WriteBoolean("night", Night);
            w.WriteBoolean("calm", Calm);
            w.WriteBoolean("guide_seen", GuideSeen);
            w.WriteEndObject();
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }     // only taste: nothing is lost
    }
}
