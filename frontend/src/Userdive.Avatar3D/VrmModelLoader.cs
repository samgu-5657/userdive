using System.Buffers.Binary;
using System.Text;
using System.Text.Json;
using Microsoft.Xna.Framework;

namespace Userdive.Avatar3D;

/// <summary>VRM usage/license metadata read from extensions.VRM (0.x) or extensions.VRMC_vrm (1.0).</summary>
public sealed record VrmMetadata(
    string SpecVersion,
    string Title,
    string Author,
    string License,
    string CommercialUsage,
    string AvatarPermission);

/// <summary>One drawable mesh primitive loaded from a GLB/VRM binary.</summary>
public sealed record LoadedPrimitive(
    string Name,
    string MaterialName,
    string Role,
    Vector3[] Positions,
    Vector3[] Normals,
    Vector2[] TexCoords,
    int[] Indices,
    Vector4 BaseColor);

/// <summary>Complete avatar mesh set loaded from full.vrm/full.glb or bust.vrm/bust.glb.</summary>
public sealed record LoadedAvatarModel(
    string SourcePath,
    VrmMetadata Metadata,
    IReadOnlyList<LoadedPrimitive> Primitives,
    Vector3 BoundsMin,
    Vector3 BoundsMax)
{
    public Vector3 Center => (BoundsMin + BoundsMax) * 0.5f;
    public Vector3 Size => BoundsMax - BoundsMin;
    public int VertexCount => Primitives.Sum(p => p.Positions.Length);
    public int TriangleCount => Primitives.Sum(p => p.Indices.Length / 3);
}

/// <summary>
/// Zero-dependency glTF 2.0 / GLB / VRM binary parser supporting both VRM 0.x and VRM 1.0 metadata.
/// </summary>
public static class VrmModelLoader
{
    private const uint GlbMagic = 0x46546C67;   // "glTF"
    private const uint ChunkJson = 0x4E4F534A;  // "JSON"
    private const uint ChunkBin = 0x004E4942;   // "BIN\0"

    public static LoadedAvatarModel? TryLoad(string path)
    {
        try
        {
            if (string.IsNullOrWhiteSpace(path) || !File.Exists(path)) return null;
            return Parse(File.ReadAllBytes(path), path);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidDataException or JsonException)
        {
            return null;
        }
    }

    public static LoadedAvatarModel Parse(ReadOnlySpan<byte> glbBytes, string sourcePath = "<memory>")
    {
        if (glbBytes.Length < 20)
            throw new InvalidDataException("GLB/VRM header is too short.");
        var magic = BinaryPrimitives.ReadUInt32LittleEndian(glbBytes[..4]);
        var version = BinaryPrimitives.ReadUInt32LittleEndian(glbBytes.Slice(4, 4));
        var totalLength = BinaryPrimitives.ReadUInt32LittleEndian(glbBytes.Slice(8, 4));
        if (magic != GlbMagic || version != 2)
            throw new InvalidDataException($"Unsupported GLB/VRM header (magic=0x{magic:X8}, version={version}).");
        if (totalLength > glbBytes.Length)
            throw new InvalidDataException("GLB/VRM file is truncated.");

        ReadOnlySpan<byte> jsonSpan = default;
        ReadOnlySpan<byte> binSpan = default;
        var offset = 12;
        while (offset + 8 <= (int)totalLength)
        {
            var chunkLength = (int)BinaryPrimitives.ReadUInt32LittleEndian(glbBytes.Slice(offset, 4));
            var chunkType = BinaryPrimitives.ReadUInt32LittleEndian(glbBytes.Slice(offset + 4, 4));
            offset += 8;
            if (chunkLength < 0 || offset + chunkLength > (int)totalLength)
                throw new InvalidDataException("GLB chunk extends past file end.");
            if (chunkType == ChunkJson) jsonSpan = glbBytes.Slice(offset, chunkLength);
            else if (chunkType == ChunkBin) binSpan = glbBytes.Slice(offset, chunkLength);
            offset += chunkLength;
        }
        if (jsonSpan.IsEmpty)
            throw new InvalidDataException("GLB/VRM is missing JSON chunk.");

        using var doc = JsonDocument.Parse(Encoding.UTF8.GetString(jsonSpan));
        var root = doc.RootElement;
        var meta = ReadMetadata(root);
        var materials = ReadMaterials(root);
        var bufferViews = root.TryGetProperty("bufferViews", out var bvEl) ? bvEl.EnumerateArray().ToArray() : [];
        var accessors = root.TryGetProperty("accessors", out var accEl) ? accEl.EnumerateArray().ToArray() : [];

        var primitives = new List<LoadedPrimitive>();
        var min = new Vector3(float.MaxValue);
        var max = new Vector3(float.MinValue);

        if (root.TryGetProperty("meshes", out var meshesEl))
        {
            foreach (var mesh in meshesEl.EnumerateArray())
            {
                var meshName = mesh.TryGetProperty("name", out var mn) ? mn.GetString() ?? "mesh" : "mesh";
                if (!mesh.TryGetProperty("primitives", out var primsEl)) continue;
                var primIndex = 0;
                foreach (var prim in primsEl.EnumerateArray())
                {
                    if (!prim.TryGetProperty("attributes", out var attrs)) continue;
                    if (!attrs.TryGetProperty("POSITION", out var posAccEl)) continue;

                    var positions = ReadVec3(accessors, bufferViews, binSpan, posAccEl.GetInt32());
                    var normals = attrs.TryGetProperty("NORMAL", out var normAccEl)
                        ? ReadVec3(accessors, bufferViews, binSpan, normAccEl.GetInt32())
                        : ComputeSmoothNormals(positions, prim, accessors, bufferViews, binSpan);
                    var texCoords = attrs.TryGetProperty("TEXCOORD_0", out var uvAccEl)
                        ? ReadVec2(accessors, bufferViews, binSpan, uvAccEl.GetInt32())
                        : new Vector2[positions.Length];
                    var indices = prim.TryGetProperty("indices", out var idxAccEl)
                        ? ReadIndices(accessors, bufferViews, binSpan, idxAccEl.GetInt32())
                        : Enumerable.Range(0, positions.Length).ToArray();

                    var (matName, baseColor) = ("default", new Vector4(0.95f, 0.96f, 1.0f, 1.0f));
                    if (prim.TryGetProperty("material", out var matIdxEl))
                    {
                        var matIdx = matIdxEl.GetInt32();
                        if (matIdx >= 0 && matIdx < materials.Count) (matName, baseColor) = materials[matIdx];
                    }

                    foreach (var p in positions)
                    {
                        min = Vector3.Min(min, p);
                        max = Vector3.Max(max, p);
                    }

                    var name = primIndex == 0 ? meshName : $"{meshName}_{primIndex}";
                    primitives.Add(new LoadedPrimitive(name, matName, ClassifyRole(name, matName), positions, normals, texCoords, indices, baseColor));
                    primIndex++;
                }
            }
        }

        if (primitives.Count == 0)
            throw new InvalidDataException("GLB/VRM contains no mesh primitives.");
        if (min.X == float.MaxValue) (min, max) = (Vector3.Zero, Vector3.One);

        return new LoadedAvatarModel(sourcePath, meta, primitives, min, max);
    }

    private static string ClassifyRole(string meshName, string materialName)
    {
        var key = $"{meshName} {materialName}".ToLowerInvariant();
        if (key.Contains("eye") || key.Contains("iris") || key.Contains("pupil")) return "eyes";
        if (key.Contains("mouth") || key.Contains("lip")) return "mouth";
        if (key.Contains("hair") || key.Contains("ahoge") || key.Contains("bang") || key.Contains("fringe")) return "hair";
        if (key.Contains("skin") || key.Contains("face") || key.Contains("head") || key.Contains("neck") || key.Contains("hand")) return "skin";
        if (key.Contains("ribbon") || key.Contains("pearl") || key.Contains("shell") || key.Contains("accent") || key.Contains("bow") || key.Contains("collar")) return "accent";
        return "outfit";
    }

    private static VrmMetadata ReadMetadata(JsonElement root)
    {
        if (root.TryGetProperty("extensions", out var ext))
        {
            if (ext.TryGetProperty("VRMC_vrm", out var vrm1) && vrm1.TryGetProperty("meta", out var m1))
            {
                var authors = m1.TryGetProperty("authors", out var a) && a.ValueKind == JsonValueKind.Array
                    ? string.Join(", ", a.EnumerateArray().Select(x => x.GetString()))
                    : "Userdive";
                return new VrmMetadata(
                    "1.0",
                    Str(m1, "name", "Lingxi"),
                    authors,
                    Str(m1, "licenseUrl", "MIT"),
                    Str(m1, "commercialUsage", "personalNonProfit"),
                    Str(m1, "avatarPermission", "everyone"));
            }
            if (ext.TryGetProperty("VRM", out var vrm0) && vrm0.TryGetProperty("meta", out var m0))
            {
                return new VrmMetadata(
                    "0.x",
                    Str(m0, "title", "Lingxi"),
                    Str(m0, "author", "Userdive"),
                    Str(m0, "licenseName", "MIT"),
                    Str(m0, "commercialUssageName", "Allow"),
                    Str(m0, "allowedUserName", "Everyone"));
            }
        }
        return new VrmMetadata("glb", "Lingxi", "Userdive", "MIT", "Allow", "Everyone");
    }

    private static List<(string Name, Vector4 Color)> ReadMaterials(JsonElement root)
    {
        var list = new List<(string, Vector4)>();
        if (!root.TryGetProperty("materials", out var matsEl)) return list;
        foreach (var m in matsEl.EnumerateArray())
        {
            var name = Str(m, "name", "material");
            var color = Vector4.One;
            if (m.TryGetProperty("pbrMetallicRoughness", out var pbr) &&
                pbr.TryGetProperty("baseColorFactor", out var cf) &&
                cf.ValueKind == JsonValueKind.Array)
            {
                var vals = cf.EnumerateArray().Select(x => (float)x.GetDouble()).ToArray();
                if (vals.Length >= 4) color = new Vector4(vals[0], vals[1], vals[2], vals[3]);
            }
            list.Add((name, color));
        }
        return list;
    }

    private static (int Offset, int Count, int ComponentType, int Stride) AccessorLayout(
        JsonElement[] accessors, JsonElement[] bufferViews, int accessorIndex)
    {
        var acc = accessors[accessorIndex];
        var bvIdx = acc.GetProperty("bufferView").GetInt32();
        var bv = bufferViews[bvIdx];
        var offset = (bv.TryGetProperty("byteOffset", out var bvo) ? bvo.GetInt32() : 0)
                   + (acc.TryGetProperty("byteOffset", out var ao) ? ao.GetInt32() : 0);
        var count = acc.GetProperty("count").GetInt32();
        var componentType = acc.GetProperty("componentType").GetInt32();
        var stride = bv.TryGetProperty("byteStride", out var bs) ? bs.GetInt32() : 0;
        return (offset, count, componentType, stride);
    }

    private static Vector3[] ReadVec3(JsonElement[] accessors, JsonElement[] bufferViews, ReadOnlySpan<byte> bin, int idx)
    {
        var (offset, count, _, stride) = AccessorLayout(accessors, bufferViews, idx);
        var step = stride > 0 ? stride : 12;
        var result = new Vector3[count];
        for (var i = 0; i < count; i++)
        {
            var at = offset + i * step;
            result[i] = new Vector3(
                BinaryPrimitives.ReadSingleLittleEndian(bin.Slice(at, 4)),
                BinaryPrimitives.ReadSingleLittleEndian(bin.Slice(at + 4, 4)),
                BinaryPrimitives.ReadSingleLittleEndian(bin.Slice(at + 8, 4)));
        }
        return result;
    }

    private static Vector2[] ReadVec2(JsonElement[] accessors, JsonElement[] bufferViews, ReadOnlySpan<byte> bin, int idx)
    {
        var (offset, count, _, stride) = AccessorLayout(accessors, bufferViews, idx);
        var step = stride > 0 ? stride : 8;
        var result = new Vector2[count];
        for (var i = 0; i < count; i++)
        {
            var at = offset + i * step;
            result[i] = new Vector2(
                BinaryPrimitives.ReadSingleLittleEndian(bin.Slice(at, 4)),
                BinaryPrimitives.ReadSingleLittleEndian(bin.Slice(at + 4, 4)));
        }
        return result;
    }

    private static int[] ReadIndices(JsonElement[] accessors, JsonElement[] bufferViews, ReadOnlySpan<byte> bin, int idx)
    {
        var (offset, count, componentType, stride) = AccessorLayout(accessors, bufferViews, idx);
        var result = new int[count];
        var elemSize = componentType switch { 5121 => 1, 5123 => 2, 5125 => 4, _ => throw new InvalidDataException($"Unsupported index type {componentType}") };
        var step = stride > 0 ? stride : elemSize;
        for (var i = 0; i < count; i++)
        {
            var at = offset + i * step;
            result[i] = componentType switch
            {
                5121 => bin[at],
                5123 => BinaryPrimitives.ReadUInt16LittleEndian(bin.Slice(at, 2)),
                5125 => (int)BinaryPrimitives.ReadUInt32LittleEndian(bin.Slice(at, 4)),
                _ => 0,
            };
        }
        return result;
    }

    private static Vector3[] ComputeSmoothNormals(Vector3[] positions, JsonElement prim, JsonElement[] accessors, JsonElement[] bufferViews, ReadOnlySpan<byte> bin)
    {
        var normals = new Vector3[positions.Length];
        var indices = prim.TryGetProperty("indices", out var idxAccEl)
            ? ReadIndices(accessors, bufferViews, bin, idxAccEl.GetInt32())
            : Enumerable.Range(0, positions.Length).ToArray();
        for (var i = 0; i + 2 < indices.Length; i += 3)
        {
            var (a, b, c) = (indices[i], indices[i + 1], indices[i + 2]);
            var n = Vector3.Cross(positions[b] - positions[a], positions[c] - positions[a]);
            normals[a] += n;
            normals[b] += n;
            normals[c] += n;
        }
        for (var i = 0; i < normals.Length; i++)
            normals[i] = normals[i].LengthSquared() > 1e-8f ? Vector3.Normalize(normals[i]) : Vector3.UnitZ;
        return normals;
    }

    private static string Str(JsonElement e, string name, string fallback) =>
        e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String && v.GetString() is { Length: > 0 } s ? s : fallback;
}
