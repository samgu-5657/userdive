using System.Numerics;
using System.Runtime.InteropServices;
using Microsoft.Xna.Framework.Graphics;
using SkiaSharp;
using Userdive.App.Controls.Avatar;

namespace Userdive.Avatar3D;

[StructLayout(LayoutKind.Sequential, Pack = 1)]
internal struct Corner : IVertexType
{
    public Vector3 At, Normal;
    public Vector2 Uv;
    public Vector3 Line;
    public byte J0, J1, J2, J3;
    public Vector4 Weight;
    public static readonly VertexDeclaration Layout = new(
        new VertexElement(0, VertexElementFormat.Vector3, VertexElementUsage.Position, 0), new VertexElement(12, VertexElementFormat.Vector3, VertexElementUsage.Normal, 0),
        new VertexElement(24, VertexElementFormat.Vector2, VertexElementUsage.TextureCoordinate, 0), new VertexElement(32, VertexElementFormat.Vector3, VertexElementUsage.TextureCoordinate, 1),
        new VertexElement(44, VertexElementFormat.Byte4, VertexElementUsage.BlendIndices, 0), new VertexElement(48, VertexElementFormat.Vector4, VertexElementUsage.BlendWeight, 0));
    readonly VertexDeclaration IVertexType.VertexDeclaration => Layout;
}

/// <summary>One model on the graphics card.</summary>
internal sealed class AvatarScene : IDisposable
{
    internal sealed class Piece(LoadedPrimitive p, VertexBuffer points, IndexBuffer corners, Corner[] rest)
    {
        public LoadedPrimitive Is { get; } = p;
        public VertexBuffer Points { get; } = points;
        public IndexBuffer Corners { get; } = corners;
        public Corner[] Rest { get; } = rest;
        public Corner[] Now { get; } = p.Morphs.Length > 0 ? (Corner[])rest.Clone() : [];
        public float[] Shown { get; } = new float[p.Morphs.Length];
    }

    private readonly Texture2D?[] _pictures;

    public AvatarScene(GraphicsDevice device, LoadedAvatarModel model)
    {
        Model = model;
        _pictures = new Texture2D?[model.Images.Count];
        var used = model.Primitives.SelectMany(p => (int[])[p.Material.Texture, p.Material.ShadeTexture, p.Material.Occlusion, p.Material.Mask]).Where(i => i >= 0 && i < _pictures.Length).ToHashSet();
        foreach (var i in used) _pictures[i] = Load(device, model.Images[i]);
        Pieces = [.. model.Primitives.Select(p => Upload(device, p)).OrderBy(p => p.Is.Material.Alpha switch { "OPAQUE" => 0, "MASK" => 1, _ => 2 }).ThenBy(p => p.Is.Material.Queue)];
    }

    public LoadedAvatarModel Model { get; }
    public Piece[] Pieces { get; }
    public Texture2D? Picture(int i) => i >= 0 && i < _pictures.Length ? _pictures[i] : null;

    /// <summary>The names in every slot, for whoever wants to offer a choice.</summary>
    public bool Shows(LoadedPrimitive p, AvatarConfig config)
    {
        if (p.Slot.Length == 0) return true;
        var wanted = config.Parts.GetValueOrDefault(p.Slot, "");
        var names = Model.Primitives.Where(o => o.Slot == p.Slot).Select(o => o.Part);
        return wanted == "none" ? false : names.Contains(wanted, StringComparer.OrdinalIgnoreCase) ? p.Part.Equals(wanted, StringComparison.OrdinalIgnoreCase) : p.Part == names.First();
    }

    private static Piece Upload(GraphicsDevice device, LoadedPrimitive p)
    {
        var rest = new Corner[p.Positions.Length];
        for (var i = 0; i < rest.Length; i++)
            rest[i] = new() { At = p.Positions[i], Normal = p.Normals[i], Uv = p.TexCoords[i], Line = p.LineNormals[i], J0 = p.Joints[i * 4], J1 = p.Joints[i * 4 + 1], J2 = p.Joints[i * 4 + 2], J3 = p.Joints[i * 4 + 3], Weight = p.Weights[i] };
        VertexBuffer points = p.Morphs.Length > 0 ? new DynamicVertexBuffer(device, Corner.Layout, rest.Length, BufferUsage.WriteOnly) : new VertexBuffer(device, Corner.Layout, rest.Length, BufferUsage.WriteOnly);
        points.SetData(rest);
        var corners = new IndexBuffer(device, IndexElementSize.ThirtyTwoBits, p.Indices.Length, BufferUsage.WriteOnly);
        corners.SetData(p.Indices);
        return new Piece(p, points, corners, rest);
    }

    /// <summary>A picture with all its smaller copies, so that it does not glitter when she is small.</summary>
    private static Texture2D? Load(GraphicsDevice device, byte[] file)
    {
        if (file.Length == 0) return null;
        using var read = SKBitmap.Decode(file);
        if (read is null) return null;
        var (w, h) = (read.Width, read.Height);
        var texture = new Texture2D(device, w, h, true, SurfaceFormat.Color);
        var now = read.Copy(SKColorType.Rgba8888);
        for (var level = 0; level < texture.LevelCount; level++)
        {
            var (lw, lh) = (Math.Max(1, w >> level), Math.Max(1, h >> level));
            if (level > 0)
            {
                var smaller = now.Resize(new SKImageInfo(lw, lh, SKColorType.Rgba8888, SKAlphaType.Unpremul), new SKSamplingOptions(SKFilterMode.Linear, SKMipmapMode.None));
                now.Dispose();
                now = smaller;
            }
            using var flat = now.AlphaType == SKAlphaType.Unpremul ? null : now.Copy();
            var bytes = new byte[lw * lh * 4];
            using (var map = now.PeekPixels())
            {
                var info = new SKImageInfo(lw, lh, SKColorType.Rgba8888, SKAlphaType.Unpremul);
                unsafe { fixed (byte* to = bytes) map.ReadPixels(info, (nint)to, lw * 4); }
            }
            texture.SetData(level, null, bytes, 0, bytes.Length);
        }
        now.Dispose();
        return texture;
    }

    public void Dispose()
    {
        foreach (var p in Pieces) { p.Points.Dispose(); p.Corners.Dispose(); }
        foreach (var t in _pictures) t?.Dispose();
    }
}
