using System.Numerics;

namespace Userdive.App.Controls.Avatar;

/// <summary>VRM usage/license metadata read from extensions.VRM (0.x) or extensions.VRMC_vrm (1.0).</summary>
public sealed record VrmMetadata(string SpecVersion, string Title, string Author, string License, string CommercialUsage, string AvatarPermission);

/// <summary>How one shape of the face moves some of the points: only the points that move are kept.</summary>
public sealed record Morph(string Name, int[] At, Vector3[] Move, Vector3[] Turn);

/// <summary>What a surface looks like, in the terms of MToon; glTF materials without it get soft defaults.</summary>
public sealed record AvatarMaterial(string Name)
{
    public Vector4 Color { get; init; } = Vector4.One;
    /// <summary>What the colour is multiplied with where no light falls.</summary>
    public Vector3 Shade { get; init; } = new(0.86f, 0.84f, 0.94f);
    public int Texture { get; init; } = -1;
    public int ShadeTexture { get; init; } = -1;
    /// <summary>Baked in Blender: how much of the surroundings reaches a point (red).</summary>
    public int Occlusion { get; init; } = -1;
    /// <summary>Ours: how much a point takes the colour of the outfit (red: main, green: second, blue: ribbon).</summary>
    public int Mask { get; init; } = -1;
    public float Shift { get; init; } = -0.05f;
    public float Toony { get; init; } = 0.9f;
    /// <summary>In metres; 0 draws no line.</summary>
    public float Outline { get; init; } = 0.0011f;
    public Vector3 OutlineColor { get; init; } = new(0.33f, 0.32f, 0.55f);
    public Vector3 Emission { get; init; }
    /// <summary>OPAQUE, MASK or BLEND.</summary>
    public string Alpha { get; init; } = "OPAQUE";
    public float Cutoff { get; init; } = 0.5f;
    public bool TwoSided { get; init; }
    public int Queue { get; init; }
}

/// <summary>One mesh to draw: everything of one mesh with one material, no more joints than a shader can hold.</summary>
public sealed class LoadedPrimitive
{
    public required string Name { get; init; }
    public required string Role { get; init; }
    public required AvatarMaterial Material { get; init; }
    public string MaterialName => Material.Name;
    public Vector4 BaseColor => Material.Color;
    public required Vector3[] Positions { get; init; }
    public required Vector3[] Normals { get; init; }
    /// <summary>One normal for every place, also where the mesh has several points there: a line drawn along them has no gaps.</summary>
    public required Vector3[] LineNormals { get; init; }
    public required Vector2[] TexCoords { get; init; }
    /// <summary>Four joints and weights for every point, as places in Palette.</summary>
    public required byte[] Joints { get; init; }
    public required Vector4[] Weights { get; init; }
    public required int[] Indices { get; init; }
    public required int[] Palette { get; init; }
    public required Matrix4x4[] Unbind { get; init; }
    public required int Mesh { get; init; }
    public required Morph[] Morphs { get; init; }
    /// <summary>For parts that can be exchanged: the place it takes ("accessory") and its name there ("shell"). Empty: always there.</summary>
    public string Slot { get; init; } = "";
    public string Part { get; init; } = "";
}

public sealed record AvatarNode(string Name, int Parent, Vector3 Move, Quaternion Turn, Vector3 Scale, Matrix4x4 World);

/// <summary>A joint that hangs and swings.</summary>
public sealed record SpringJoint(int Node, int Tail, Vector3 TailOffset, float Stiffness, float Drag, float Gravity, Vector3 GravityDirection, float Radius);
public sealed record SpringCollider(int Node, Vector3 Offset, Vector3? End, float Radius);
public sealed record SpringChain(SpringJoint[] Joints, SpringCollider[] Colliders);

/// <summary>Complete avatar loaded from full.vrm/full.glb or bust.vrm/bust.glb. She stands on y = 0 and looks along +Z.</summary>
public sealed record LoadedAvatarModel(string SourcePath, VrmMetadata Metadata, IReadOnlyList<LoadedPrimitive> Primitives, Vector3 BoundsMin, Vector3 BoundsMax)
{
    public AvatarNode[] Nodes { get; init; } = [];
    /// <summary>The bones of a person by their VRM name ("head", "leftUpperArm") and the node of each.</summary>
    public IReadOnlyDictionary<string, int> Bones { get; init; } = new Dictionary<string, int>();
    /// <summary>VRM 1.0 names ("happy", "aa", "blink"), each with shapes of meshes and how far they go.</summary>
    public IReadOnlyDictionary<string, (int Mesh, int Morph, float Weight)[]> Expressions { get; init; } = new Dictionary<string, (int, int, float)[]>();
    public IReadOnlyList<SpringChain> Springs { get; init; } = [];
    /// <summary>The pictures as they lie in the file (PNG, JPEG or WebP).</summary>
    public IReadOnlyList<byte[]> Images { get; init; } = [];

    public Vector3 Center => (BoundsMin + BoundsMax) * 0.5f;
    public Vector3 Size => BoundsMax - BoundsMin;
    public int VertexCount => Primitives.Sum(p => p.Positions.Length);
    public int TriangleCount => Primitives.Sum(p => p.Indices.Length / 3);
    /// <summary>
    /// Whether a piece belongs to what she wears now. Of the parts for one place only the chosen one shows; nothing chosen, or a name this
    /// model does not have, means the first hair there is, and no ornaments.
    /// </summary>
    public bool Shows(LoadedPrimitive piece, AvatarConfig config)
    {
        if (piece.Slot.Length == 0) return true;
        var there = Primitives.Where(p => p.Slot == piece.Slot).Select(p => p.Part).Distinct().ToArray();
        var wanted = config.Parts.GetValueOrDefault(piece.Slot, "");
        if (!there.Contains(wanted, StringComparer.OrdinalIgnoreCase)) wanted = piece.Slot == "hair" && wanted != "none" ? there[0] : "";
        return piece.Part.Equals(wanted, StringComparison.OrdinalIgnoreCase);
    }

    public Vector3? BoneAt(string bone) => Bones.TryGetValue(bone, out var n) ? Nodes[n].World.Translation : null;
}
