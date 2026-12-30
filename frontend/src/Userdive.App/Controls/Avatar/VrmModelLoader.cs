using System.Buffers.Binary;
using System.Numerics;
using System.Text.Json;

namespace Userdive.App.Controls.Avatar;

/// <summary>
/// Reads glTF 2.0 in one file (.glb) and VRM 0.x and 1.0, which are the same with more words in it: bones, faces, hanging parts and
/// terms of use. No other library is needed, and nothing here knows how it will be drawn.
/// </summary>
public static class VrmModelLoader
{
    /// <summary>So many joints fit into the constants of a vertex shader; a mesh with more of them is divided.</summary>
    public const int MostJoints = 68;

    public static LoadedAvatarModel? TryLoad(string path)
    {
        try
        {
            if (string.IsNullOrWhiteSpace(path) || !File.Exists(path)) return null;
            return Parse(File.ReadAllBytes(path), path);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidDataException or JsonException or InvalidOperationException
                                      or KeyNotFoundException or IndexOutOfRangeException or ArgumentException or FormatException or OverflowException)
        {
            return null;                     // a broken file is no reason to fall over: the picture takes its place
        }
    }

    public static LoadedAvatarModel Parse(ReadOnlySpan<byte> file, string sourcePath = "<memory>") => new Reader(file).Read(sourcePath);

    private sealed class Reader
    {
        private readonly JsonElement _root;
        private readonly byte[] _bin = [];
        private readonly JsonElement[] _views, _accessors, _nodes, _materials, _textures;
        private readonly int[] _parent;
        private readonly Matrix4x4[] _world;
        private readonly bool _old;          // VRM 0.x: she looks along -Z

        public Reader(ReadOnlySpan<byte> file)
        {
            if (file.Length < 20) throw new InvalidDataException("GLB/VRM header is too short.");
            if (U32(file) != 0x46546C67 || U32(file[4..]) != 2) throw new InvalidDataException("This is no GLB/VRM file of version 2.");
            var total = (int)U32(file[8..]);
            if (total > file.Length) throw new InvalidDataException("GLB/VRM file is truncated.");
            ReadOnlySpan<byte> text = default;
            for (var at = 12; at + 8 <= total;)
            {
                var (length, kind) = ((int)U32(file[at..]), U32(file[(at + 4)..]));
                at += 8;
                if (length < 0 || at + length > total) throw new InvalidDataException("GLB chunk extends past file end.");
                if (kind == 0x4E4F534A && text.IsEmpty) text = file.Slice(at, length);
                else if (kind == 0x004E4942 && _bin.Length == 0) _bin = file.Slice(at, length).ToArray();
                at += length;
            }
            if (text.IsEmpty) throw new InvalidDataException("GLB/VRM is missing JSON chunk.");
            using (var doc = JsonDocument.Parse(text.ToArray())) _root = doc.RootElement.Clone();
            (_views, _accessors, _nodes, _materials, _textures) = (List("bufferViews"), List("accessors"), List("nodes"), List("materials"), List("textures"));
            _old = Extension("VRM") is not null && Extension("VRMC_vrm") is null;
            _parent = new int[_nodes.Length];
            _world = new Matrix4x4[_nodes.Length];
            Array.Fill(_parent, -1);
            for (var i = 0; i < _nodes.Length; i++) foreach (var c in Many(_nodes[i], "children")) _parent[c.GetInt32()] = i;
            var done = new bool[_nodes.Length];
            for (var i = 0; i < _nodes.Length; i++) World(i, done, 0);
        }

        private static uint U32(ReadOnlySpan<byte> b) => BinaryPrimitives.ReadUInt32LittleEndian(b);
        private JsonElement[] List(string name) => Many(_root, name).ToArray();
        private static IEnumerable<JsonElement> Many(JsonElement e, string name) => Get(e, name) is { ValueKind: JsonValueKind.Array } a ? a.EnumerateArray() : [];
        private static JsonElement? Get(JsonElement e, string name) => e.ValueKind == JsonValueKind.Object && e.TryGetProperty(name, out var v) ? v : null;
        private static string Text(JsonElement e, string name, string other = "") => Get(e, name) is { ValueKind: JsonValueKind.String } v && v.GetString() is { Length: > 0 } s ? s : other;
        private static float Number(JsonElement e, string name, float other) => Get(e, name) is { ValueKind: JsonValueKind.Number } v ? (float)v.GetDouble() : other;
        private static int Index(JsonElement e, string name) => Get(e, name) is { ValueKind: JsonValueKind.Number } v ? v.GetInt32() : -1;
        private static bool Yes(JsonElement e, string name) => Get(e, name) is { ValueKind: JsonValueKind.True };
        private static float[]? Numbers(JsonElement e, string name) => Get(e, name) is { ValueKind: JsonValueKind.Array } a ? a.EnumerateArray().Select(x => (float)x.GetDouble()).ToArray() : null;
        private static Vector3 V3(float[]? n, Vector3 other) => n is { Length: >= 3 } ? new(n[0], n[1], n[2]) : other;
        private JsonElement? Extension(string name) => Get(_root, "extensions") is { } x ? Get(x, name) : null;

        private Matrix4x4 World(int i, bool[] done, int depth)
        {
            if (done[i]) return _world[i];
            if (depth > 512) throw new InvalidDataException("The nodes go round in a circle.");
            var (move, turn, scale) = Local(i);
            var own = Matrix4x4.CreateScale(scale) * Matrix4x4.CreateFromQuaternion(turn) * Matrix4x4.CreateTranslation(move);
            var root = _old ? Matrix4x4.CreateRotationY(MathF.PI) : Matrix4x4.Identity;
            _world[i] = own * (_parent[i] >= 0 ? World(_parent[i], done, depth + 1) : root);
            done[i] = true;
            return _world[i];
        }

        private (Vector3 Move, Quaternion Turn, Vector3 Scale) Local(int i)
        {
            if (Numbers(_nodes[i], "matrix") is { Length: 16 } m)
            {
                Matrix4x4.Decompose(new(m[0], m[1], m[2], m[3], m[4], m[5], m[6], m[7], m[8], m[9], m[10], m[11], m[12], m[13], m[14], m[15]), out var s, out var r, out var t);
                return (t, r, s);
            }
            var q = Numbers(_nodes[i], "rotation");
            return (V3(Numbers(_nodes[i], "translation"), default), q is { Length: 4 } ? new(q[0], q[1], q[2], q[3]) : Quaternion.Identity, V3(Numbers(_nodes[i], "scale"), Vector3.One));
        }

        /// <summary>Any accessor as numbers: whole numbers that stand for parts of one, and the sparse kind that names only what differs from 0.</summary>
        private float[] Floats(int index, int width)
        {
            var a = _accessors[index];
            var (count, kind, unit) = (a.GetProperty("count").GetInt32(), a.GetProperty("componentType").GetInt32(), Yes(a, "normalized"));
            var into = new float[count * width];
            if (Index(a, "bufferView") is >= 0 and var view) Fill(into, view, (int)Number(a, "byteOffset", 0), count, width, kind, unit);
            if (Get(a, "sparse") is { } sparse)
            {
                var (n, ix, vs) = (sparse.GetProperty("count").GetInt32(), sparse.GetProperty("indices"), sparse.GetProperty("values"));
                var (at, values) = (new float[n], new float[n * width]);
                Fill(at, ix.GetProperty("bufferView").GetInt32(), (int)Number(ix, "byteOffset", 0), n, 1, ix.GetProperty("componentType").GetInt32(), false);
                Fill(values, vs.GetProperty("bufferView").GetInt32(), (int)Number(vs, "byteOffset", 0), n, width, kind, unit);
                for (var i = 0; i < n; i++) Array.Copy(values, i * width, into, (int)at[i] * width, width);
            }
            return into;
        }

        private void Fill(float[] into, int view, int offset, int count, int width, int kind, bool unit)
        {
            var size = kind switch { 5120 or 5121 => 1, 5122 or 5123 => 2, 5125 or 5126 => 4, _ => throw new InvalidDataException($"Unknown kind of number {kind}.") };
            var v = _views[view];
            var (start, stride) = ((int)Number(v, "byteOffset", 0) + offset, (int)Number(v, "byteStride", 0));
            if (stride == 0) stride = size * width;
            for (var i = 0; i < count; i++)
            for (var k = 0; k < width; k++)
            {
                var b = _bin.AsSpan(start + i * stride + k * size, size);
                into[i * width + k] = kind switch
                {
                    5126 => BinaryPrimitives.ReadSingleLittleEndian(b),
                    5125 => U32(b),
                    5123 => BinaryPrimitives.ReadUInt16LittleEndian(b) / (unit ? 65535f : 1),
                    5122 => MathF.Max(BinaryPrimitives.ReadInt16LittleEndian(b) / (unit ? 32767f : 1), unit ? -1 : float.MinValue),
                    5121 => b[0] / (unit ? 255f : 1),
                    _ => MathF.Max((sbyte)b[0] / (unit ? 127f : 1), unit ? -1 : float.MinValue),
                };
            }
        }

        private Vector3[] Points(int index)
        {
            var n = Floats(index, 3);
            var p = new Vector3[n.Length / 3];
            for (var i = 0; i < p.Length; i++) p[i] = new(n[i * 3], n[i * 3 + 1], n[i * 3 + 2]);
            return p;
        }

        public LoadedAvatarModel Read(string path)
        {
            var materials = Materials();
            var primitives = new List<LoadedPrimitive>();
            var meshes = List("meshes");
            for (var node = 0; node < _nodes.Length; node++)
            {
                if (Index(_nodes[node], "mesh") is not (>= 0 and var m)) continue;
                var name = Text(meshes[m], "name", Text(_nodes[node], "name", "mesh"));
                var extra = Get(meshes[m], "extras") is { } x ? Get(x, "userdive") : null;
                var targets = Get(meshes[m], "extras") is { } y ? Many(y, "targetNames").Select(t => t.GetString() ?? "").ToArray() : [];
                // many small pieces with the same material are one to draw
                var alike = Many(meshes[m], "primitives").Where(p => (int)Number(p, "mode", 4) == 4 && Get(p, "attributes") is { } a && Index(a, "POSITION") >= 0)
                    .GroupBy(p => (Material: Index(p, "material"), Points: Index(p.GetProperty("attributes"), "POSITION"))).ToArray();
                foreach (var (group, nth) in alike.Select((g, i) => (g, i)))
                {
                    var material = group.Key.Material >= 0 && group.Key.Material < materials.Length ? materials[group.Key.Material] : new AvatarMaterial("default");
                    primitives.AddRange(Pieces(group.ToArray(), nth == 0 ? name : $"{name}_{nth}", node, m, material, targets, extra));
                }
            }
            if (primitives.Count == 0) throw new InvalidDataException("GLB/VRM contains no mesh primitives.");

            var (min, max) = (new Vector3(float.MaxValue), new Vector3(float.MinValue));
            foreach (var p in primitives)
            {
                var skin = p.Palette.Select((n, i) => p.Unbind[i] * _world[n]).ToArray();
                for (var i = 0; i < p.Positions.Length; i++)
                {
                    var at = Vector3.Transform(p.Positions[i], skin[p.Joints[i * 4]]);
                    (min, max) = (Vector3.Min(min, at), Vector3.Max(max, at));
                }
            }
            var nodes = _nodes.Select((n, i) => { var (t, r, s) = Local(i); return new AvatarNode(Text(n, "name", $"node{i}"), _parent[i], t, r, s, _world[i]); }).ToArray();
            return new(path, Terms(), primitives, min, max) { Nodes = nodes, Bones = Bones(), Expressions = Expressions(), Springs = Springs(), Images = Images() };
        }

        private IEnumerable<LoadedPrimitive> Pieces(JsonElement[] group, string name, int node, int mesh, AvatarMaterial material, string[] targets, JsonElement? extra)
        {
            var a = group[0].GetProperty("attributes");
            var points = Points(Index(a, "POSITION"));
            var corners = group.SelectMany(p => Index(p, "indices") is >= 0 and var i ? Floats(i, 1).Select(f => (int)f) : Enumerable.Range(0, points.Length)).ToArray();
            var normals = Index(a, "NORMAL") is >= 0 and var n ? Points(n) : Smooth(points, corners);
            var uv = Index(a, "TEXCOORD_0") is >= 0 and var u ? Floats(u, 2) : new float[points.Length * 2];
            var skin = Index(_nodes[node], "skin");
            var (joints, weights, bones, unbind) = (new float[points.Length * 4], new float[points.Length * 4], (int[])[node], (Matrix4x4[])[Matrix4x4.Identity]);
            if (skin >= 0 && Index(a, "JOINTS_0") >= 0 && Index(a, "WEIGHTS_0") >= 0)
            {
                var s = _root.GetProperty("skins")[skin];
                bones = Many(s, "joints").Select(j => j.GetInt32()).ToArray();
                (joints, weights, unbind) = (Floats(Index(a, "JOINTS_0"), 4), Floats(Index(a, "WEIGHTS_0"), 4), new Matrix4x4[bones.Length]);
                var f = Index(s, "inverseBindMatrices") is >= 0 and var b ? Floats(b, 16) : null;
                for (var i = 0; i < bones.Length; i++)
                    unbind[i] = f is null ? Matrix4x4.Identity : new(f[i * 16], f[i * 16 + 1], f[i * 16 + 2], f[i * 16 + 3], f[i * 16 + 4], f[i * 16 + 5], f[i * 16 + 6], f[i * 16 + 7],
                                                                     f[i * 16 + 8], f[i * 16 + 9], f[i * 16 + 10], f[i * 16 + 11], f[i * 16 + 12], f[i * 16 + 13], f[i * 16 + 14], f[i * 16 + 15]);
            }
            else for (var i = 0; i < points.Length; i++) weights[i * 4] = 1;

            var shapes = Many(group[0], "targets").Select((t, i) => (Name: i < targets.Length ? targets[i] : $"shape{i}", Move: Index(t, "POSITION") is >= 0 and var p ? Points(p) : null, Turn: Index(t, "NORMAL") is >= 0 and var q ? Points(q) : null)).ToArray();
            var line = OneNormalEach(points, normals);

            // divide where there are too many joints, and leave out the points nobody uses
            for (var from = 0; from < corners.Length;)
            {
                var (mine, place, order, index) = (new List<int>(), new Dictionary<int, int>(), new List<int>(), new List<int>());
                var known = new Dictionary<int, int>();
                for (; from < corners.Length; from += 3)
                {
                    var fresh = new HashSet<int>();
                    for (var c = 0; c < 3; c++) for (var k = 0; k < 4; k++)
                        if (weights[corners[from + c] * 4 + k] > 0 && (int)joints[corners[from + c] * 4 + k] is var j && !place.ContainsKey(j)) fresh.Add(j);
                    if (mine.Count + fresh.Count > MostJoints) break;
                    foreach (var j in fresh) { place[j] = mine.Count; mine.Add(j); }
                    for (var c = 0; c < 3; c++)
                    {
                        var v = corners[from + c];
                        if (!known.TryGetValue(v, out var at)) { known[v] = at = order.Count; order.Add(v); }
                        index.Add(at);
                    }
                }
                if (order.Count == 0) yield break;
                var (jj, ww) = (new byte[order.Count * 4], new Vector4[order.Count]);
                for (var i = 0; i < order.Count; i++)
                {
                    var sum = 0f;
                    // the heaviest joint first: whoever wants only one takes that
                    var four = Enumerable.Range(0, 4).Select(k => (Joint: (int)joints[order[i] * 4 + k], Weight: weights[order[i] * 4 + k])).OrderByDescending(t => t.Weight).ToArray();
                    for (var k = 0; k < 4; k++) if (four[k].Weight > 0) { jj[i * 4 + k] = (byte)place[four[k].Joint]; sum += four[k].Weight; }
                    ww[i] = sum > 0 ? new Vector4(four[0].Weight, four[1].Weight, four[2].Weight, four[3].Weight) / sum : Vector4.UnitX;
                }
                var morphs = new List<Morph>();
                foreach (var (label, move, turn) in shapes)
                {
                    var at = Enumerable.Range(0, order.Count).Where(i => move is not null && move[order[i]].LengthSquared() > 1e-12f || turn is not null && turn[order[i]].LengthSquared() > 1e-8f).ToArray();
                    morphs.Add(new(label, at, [.. at.Select(i => move?[order[i]] ?? default)], [.. at.Select(i => turn?[order[i]] ?? default)]));
                }
                yield return new()
                {
                    Name = name, Role = Role(name, material.Name), Material = material, Mesh = mesh, Morphs = morphs.All(m => m.At.Length == 0) ? [] : [.. morphs],
                    Positions = [.. order.Select(i => points[i])], Normals = [.. order.Select(i => normals[i])], LineNormals = [.. order.Select(i => line[i])],
                    TexCoords = [.. order.Select(i => new Vector2(uv[i * 2], uv[i * 2 + 1]))], Joints = jj, Weights = ww, Indices = [.. index],
                    Palette = [.. mine.Select(j => bones[j])], Unbind = [.. mine.Select(j => unbind[j])],
                    Slot = extra is { } e ? Text(e, "slot") : "", Part = extra is { } f2 ? Text(f2, "part") : "",
                };
            }
        }

        private static string Role(string mesh, string material)
        {
            var key = $"{mesh} {material}".ToLowerInvariant();
            bool Has(params ReadOnlySpan<string> words) { foreach (var w in words) if (key.Contains(w)) return true; return false; }
            if (Has("brow", "lash", "eyeline")) return "lines";
            if (Has("ribbon", "pearl", "shell", "accent", "bow", "collar")) return "accent";
            if (Has("eyewhite")) return "eyewhite";
            if (Has("highlight", "eyeextra")) return "glint";
            if (Has("eye", "iris", "pupil")) return "eyes";
            if (Has("mouth", "lip")) return "mouth";
            if (Has("hair", "ahoge", "bang", "fringe")) return "hair";
            if (Has("shoe", "boot", "tops", "cloth", "outfit", "skirt")) return "outfit";
            if (Has("face", "head")) return "skin";
            if (Has("skin", "neck", "hand", "body")) return "skin";
            return "outfit";
        }

        private static Vector3[] Smooth(Vector3[] points, int[] corners)
        {
            var normals = new Vector3[points.Length];
            for (var i = 0; i + 2 < corners.Length; i += 3)
            {
                var (a, b, c) = (corners[i], corners[i + 1], corners[i + 2]);
                var n = Vector3.Cross(points[b] - points[a], points[c] - points[a]);
                (normals[a], normals[b], normals[c]) = (normals[a] + n, normals[b] + n, normals[c] + n);
            }
            for (var i = 0; i < normals.Length; i++) normals[i] = normals[i].LengthSquared() > 1e-16f ? Vector3.Normalize(normals[i]) : Vector3.UnitZ;
            return normals;
        }

        private static Vector3[] OneNormalEach(Vector3[] points, Vector3[] normals)
        {
            var sum = new Dictionary<(int, int, int), Vector3>(points.Length);
            static (int, int, int) Key(Vector3 p) => ((int)MathF.Round(p.X * 2e4f), (int)MathF.Round(p.Y * 2e4f), (int)MathF.Round(p.Z * 2e4f));
            for (var i = 0; i < points.Length; i++) sum[Key(points[i])] = sum.GetValueOrDefault(Key(points[i])) + normals[i];
            var one = new Vector3[points.Length];
            for (var i = 0; i < points.Length; i++) one[i] = sum[Key(points[i])] is var n && n.LengthSquared() > 1e-6f ? Vector3.Normalize(n) : normals[i];
            return one;
        }

        private int Picture(JsonElement? texture) => texture is { } t && Index(t, "index") is >= 0 and var i && i < _textures.Length ? Index(_textures[i], "source") is >= 0 and var s ? s
            : Get(_textures[i], "extensions") is { } x && Get(x, "EXT_texture_webp") is { } w ? Index(w, "source") : -1 : -1;

        private AvatarMaterial[] Materials()
        {
            var old = _old && Extension("VRM") is { } v ? Many(v, "materialProperties").ToArray() : [];
            return [.. _materials.Select((m, i) =>
            {
                var pbr = Get(m, "pbrMetallicRoughness") ?? default;
                var c = Numbers(pbr, "baseColorFactor");
                var own = Get(m, "extras") is { } x ? Get(x, "userdive") : null;
                var name = Text(m, "name", "material");
                var found = new AvatarMaterial(name)
                {
                    Color = c is { Length: 4 } ? new(c[0], c[1], c[2], c[3]) : Vector4.One,
                    Texture = Picture(Get(pbr, "baseColorTexture")),
                    Occlusion = Picture(Get(m, "occlusionTexture")),
                    Mask = own is { } o && Index(o, "mask") is >= 0 and var k && k < _textures.Length ? Index(_textures[k], "source") : -1,
                    Emission = V3(Numbers(m, "emissiveFactor"), default),
                    Alpha = Text(m, "alphaMode", "OPAQUE"), Cutoff = Number(m, "alphaCutoff", 0.5f), TwoSided = Yes(m, "doubleSided"),
                };
                if (Get(m, "extensions") is { } e && Get(e, "VRMC_materials_mtoon") is { } toon)
                    return found with
                    {
                        Shade = V3(Numbers(toon, "shadeColorFactor"), found.Shade), ShadeTexture = Picture(Get(toon, "shadeMultiplyTexture")),
                        Shift = Number(toon, "shadingShiftFactor", 0), Toony = Number(toon, "shadingToonyFactor", 0.9f),
                        Outline = Text(toon, "outlineWidthMode", "none") == "none" ? 0 : Number(toon, "outlineWidthFactor", 0), OutlineColor = V3(Numbers(toon, "outlineColorFactor"), default),
                        Queue = (int)Number(toon, "renderQueueOffsetNumber", 0),
                    };
                if (i >= old.Length || !Text(old[i], "shader").Contains("MToon")) return found;
                JsonElement numbers = Get(old[i], "floatProperties") ?? default, colours = Get(old[i], "vectorProperties") ?? default;
                var shade = V3(Numbers(colours, "_ShadeColor"), Vector3.One);
                return found with
                {
                    Shade = Vector3.Max(shade, new(0.35f)), Shift = Number(numbers, "_ShadeShift", 0), Toony = Number(numbers, "_ShadeToony", 0.9f),
                    Outline = Number(numbers, "_OutlineWidthMode", 0) == 0 ? 0 : Number(numbers, "_OutlineWidth", 0) * 0.01f, OutlineColor = V3(Numbers(colours, "_OutlineColor"), default),
                    Queue = (int)Number(old[i], "renderQueue", 2000) is var q && q >= 2500 ? q - 3000 : 0,
                };
            })];
        }

        private byte[][] Images() => [.. List("images").Select(i => Index(i, "bufferView") is >= 0 and var v
            ? _bin.AsSpan((int)Number(_views[v], "byteOffset", 0), _views[v].GetProperty("byteLength").GetInt32()).ToArray() : [])];

        private Dictionary<string, int> Bones()
        {
            var bones = new Dictionary<string, int>();
            if (Extension("VRMC_vrm") is { } v1 && Get(v1, "humanoid") is { } h1 && Get(h1, "humanBones") is { ValueKind: JsonValueKind.Object } all)
                foreach (var b in all.EnumerateObject()) bones[b.Name] = Index(b.Value, "node");
            else if (Extension("VRM") is { } v0 && Get(v0, "humanoid") is { } h0)
                foreach (var b in Many(h0, "humanBones"))
                    // the thumb was counted from another joint in the old version
                    bones[Text(b, "bone") switch { "leftThumbProximal" => "leftThumbMetacarpal", "leftThumbIntermediate" => "leftThumbProximal", "rightThumbProximal" => "rightThumbMetacarpal", "rightThumbIntermediate" => "rightThumbProximal", var n => n }] = Index(b, "node");
            foreach (var bad in bones.Where(b => b.Value < 0 || b.Value >= _nodes.Length).Select(b => b.Key).ToArray()) bones.Remove(bad);
            return bones;
        }

        private Dictionary<string, (int, int, float)[]> Expressions()
        {
            var found = new Dictionary<string, (int, int, float)[]>(StringComparer.OrdinalIgnoreCase);
            if (Extension("VRMC_vrm") is { } v1 && Get(v1, "expressions") is { } x)
            {
                foreach (var kind in (string[])["preset", "custom"])
                    if (Get(x, kind) is { ValueKind: JsonValueKind.Object } all)
                        foreach (var e in all.EnumerateObject())
                            found[e.Name] = [.. Many(e.Value, "morphTargetBinds").Where(b => Index(_nodes[Index(b, "node")], "mesh") >= 0).Select(b => (Index(_nodes[Index(b, "node")], "mesh"), Index(b, "index"), Number(b, "weight", 1)))];
            }
            else if (Extension("VRM") is { } v0 && Get(v0, "blendShapeMaster") is { } m)
                foreach (var g in Many(m, "blendShapeGroups"))
                {
                    var name = Text(g, "presetName").ToLowerInvariant();
                    name = name switch
                    {
                        "a" => "aa", "i" => "ih", "u" => "ou", "e" => "ee", "o" => "oh", "joy" => "happy", "sorrow" => "sad", "fun" => "relaxed",
                        "blink_l" => "blinkLeft", "blink_r" => "blinkRight", "" or "unknown" => Text(g, "name").ToLowerInvariant(), _ => name,
                    };
                    found[name] = [.. Many(g, "binds").Select(b => (Index(b, "mesh"), Index(b, "index"), Number(b, "weight", 100) / 100))];
                }
            return found;
        }

        private List<SpringChain> Springs()
        {
            var chains = new List<SpringChain>();
            if (Extension("VRMC_springBone") is { } s)
            {
                var colliders = Many(s, "colliders").Select(c => One(Index(c, "node"), Get(c, "shape") ?? default)).ToArray();
                var groups = Many(s, "colliderGroups").Select(g => Many(g, "colliders").Select(i => colliders[i.GetInt32()]).OfType<SpringCollider>().ToArray()).ToArray();
                foreach (var spring in Many(s, "springs"))
                {
                    var j = Many(spring, "joints").ToArray();
                    var joints = new List<SpringJoint>();
                    for (var i = 0; i + 1 < j.Length; i++)
                        joints.Add(new(Index(j[i], "node"), Index(j[i + 1], "node"), default, Number(j[i], "stiffness", 1), Number(j[i], "dragForce", 0.5f), Number(j[i], "gravityPower", 0), V3(Numbers(j[i], "gravityDir"), -Vector3.UnitY), Number(j[i], "hitRadius", 0)));
                    if (joints.Count > 0) chains.Add(new([.. joints], [.. Many(spring, "colliderGroups").SelectMany(g => groups[g.GetInt32()])]));
                }
            }
            else if (Extension("VRM") is { } v0 && Get(v0, "secondaryAnimation") is { } old)
            {
                var groups = Many(old, "colliderGroups").Select(g => Many(g, "colliders").Select(c => new SpringCollider(Index(g, "node"), Flip(Get(c, "offset")), null, Number(c, "radius", 0))).ToArray()).ToArray();
                foreach (var g in Many(old, "boneGroups"))
                foreach (var b in Many(g, "bones"))
                    Down(b.GetInt32(), [], g, [.. Many(g, "colliderGroups").SelectMany(i => groups[i.GetInt32()])]);
            }
            return chains;

            void Down(int node, List<SpringJoint> above, JsonElement g, SpringCollider[] around)
            {
                var children = Enumerable.Range(0, _nodes.Length).Where(i => _parent[i] == node).ToArray();
                var joint = new SpringJoint(node, children.Length > 0 ? children[0] : -1, children.Length > 0 ? default : new Vector3(0, -0.07f, 0),
                    Number(g, "stiffiness", 1), Number(g, "dragForce", 0.4f), Number(g, "gravityPower", 0), V3(Get(g, "gravityDir") is { } d ? [Number(d, "x", 0), Number(d, "y", -1), Number(d, "z", 0)] : null, -Vector3.UnitY), Number(g, "hitRadius", 0.02f));
                List<SpringJoint> all = [.. above, joint];
                if (children.Length <= 1 && (children.Length == 0 || all.Count > 40)) chains.Add(new([.. all], around));
                else if (children.Length == 1) Down(children[0], all, g, around);
                else { chains.Add(new([.. all], around)); foreach (var c in children[1..]) Down(c, [], g, around); Down(children[0], [], g, around); }
            }
            static Vector3 Flip(JsonElement? v) => v is { } o ? new(Number(o, "x", 0), Number(o, "y", 0), -Number(o, "z", 0)) : default;      // written down for the hand of Unity
        }

        private static SpringCollider? One(int node, JsonElement shape)
        {
            if (Get(shape, "sphere") is { } ball) return new(node, V3(Numbers(ball, "offset"), default), null, Number(ball, "radius", 0));
            if (Get(shape, "capsule") is { } rod) return new(node, V3(Numbers(rod, "offset"), default), V3(Numbers(rod, "tail"), default), Number(rod, "radius", 0));
            return null;
        }

        private VrmMetadata Terms()
        {
            if (Extension("VRMC_vrm") is { } v1 && Get(v1, "meta") is { } m)
                return new("1.0", Text(m, "name", "Lingxi"), string.Join(", ", Many(m, "authors").Select(a => a.GetString())) is { Length: > 0 } who ? who : "Userdive",
                    Text(m, "otherLicenseUrl", Text(m, "licenseUrl", "unknown")), Text(m, "commercialUsage", "personalNonProfit"), Text(m, "avatarPermission", "onlyAuthor"));
            if (Extension("VRM") is { } v0 && Get(v0, "meta") is { } o)
                return new("0.x", Text(o, "title", "Lingxi"), Text(o, "author", "unknown"), Text(o, "licenseName", "unknown"), Text(o, "commercialUssageName", "Disallow"), Text(o, "allowedUserName", "OnlyAuthor"));
            return new("glb", "GLB", "unknown", "unknown", "unknown", "unknown");      // a bare GLB says nothing about its terms, so nothing is made up
        }
    }
}
