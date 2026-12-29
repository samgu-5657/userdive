using System.Text;
using System.Text.Json;

namespace Userdive.App.Backend;

/// <summary>What stands behind the window. Orders go in, events come out, one JSON object each (docs/FRONTEND.md).</summary>
public interface IBackend
{
    /// <summary>Raised in any thread.</summary>
    event Action<JsonElement>? Said;

    void Order(string what, params object[] args);
}

public static class OrderLine
{
    /// <summary>Written by hand: the web page is trimmed and has no reflection to spare.</summary>
    public static string Write(string what, params object[] args)
    {
        using var buffer = new MemoryStream();
        using (var json = new Utf8JsonWriter(buffer))
        {
            json.WriteStartObject();
            json.WriteString("do", what);
            json.WriteStartArray("args");
            foreach (var arg in args)
            {
                switch (arg)
                {
                    case string text: json.WriteStringValue(text); break;
                    case bool yes: json.WriteBooleanValue(yes); break;
                    case int number: json.WriteNumberValue(number); break;
                    default: throw new ArgumentException($"{arg.GetType()} cannot be sent");
                }
            }
            json.WriteEndArray();
            json.WriteEndObject();
        }
        return Encoding.UTF8.GetString(buffer.ToArray());
    }
}

public static class EventReading
{
    public static string Text(this JsonElement e, string name) =>
        e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString()! : "";

    public static bool Yes(this JsonElement e, string name) =>
        e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.True;

    public static int Number(this JsonElement e, string name, int otherwise = 0) =>
        e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out var n) ? n : otherwise;

    public static IEnumerable<JsonElement> List(this JsonElement e, string name) =>
        e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Array ? v.EnumerateArray() : [];

    public static IEnumerable<string> Texts(this JsonElement e, string name) =>
        e.List(name).Where(v => v.ValueKind == JsonValueKind.String).Select(v => v.GetString()!);
}
