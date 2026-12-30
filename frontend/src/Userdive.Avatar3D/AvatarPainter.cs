using System.Numerics;
using System.Runtime.InteropServices;
using Microsoft.Xna.Framework.Graphics;
using Userdive.App.Controls.Avatar;
using Color = Microsoft.Xna.Framework.Color;
using X = Microsoft.Xna.Framework;

namespace Userdive.Avatar3D;

/// <summary>Draws one figure: first what the light sees, for the shadows, then the lines round everything, then the figure; twice as big as asked and then made smaller.</summary>
internal sealed class AvatarPainter : IDisposable
{
    private const int ShadowSize = 2048;
    private static readonly Vector3 Light = Vector3.Normalize(new(-0.42f, 0.66f, 0.80f));
    private readonly Effect _effect;
    private readonly RenderTarget2D _shadows;
    private readonly Texture2D _white, _black;
    private readonly SpriteBatch _batch;
    private readonly Vector4[] _joints = new Vector4[VrmModelLoader.MostJoints * 3];
    private readonly X.Vector4[] _rows = new X.Vector4[VrmModelLoader.MostJoints * 3];
    private readonly Dictionary<(int, int), (RenderTarget2D Big, RenderTarget2D Small)> _targets = [];
    private static readonly RasterizerState Front = new() { CullMode = CullMode.CullClockwiseFace, MultiSampleAntiAlias = true }, Back = new() { CullMode = CullMode.CullCounterClockwiseFace, MultiSampleAntiAlias = true }, Both = new() { CullMode = CullMode.None, MultiSampleAntiAlias = true };
    private static readonly DepthStencilState OnlyLook = new() { DepthBufferEnable = true, DepthBufferWriteEnable = false, DepthBufferFunction = CompareFunction.LessEqual };

    public AvatarPainter(GraphicsDevice device)
    {
        Device = device;
        using var file = typeof(AvatarPainter).Assembly.GetManifestResourceStream("Avatar.mgfx") ?? throw new InvalidOperationException("Avatar.mgfx");
        var code = new byte[file.Length];
        file.ReadExactly(code);
        _effect = new Effect(device, code);
        _shadows = new RenderTarget2D(device, ShadowSize, ShadowSize, false, SurfaceFormat.Single, DepthFormat.Depth24);
        _batch = new SpriteBatch(device);
        _white = new Texture2D(device, 1, 1);
        _white.SetData([Color.White]);
        _black = new Texture2D(device, 1, 1);
        _black.SetData([new Color(0, 0, 0, 0)]);
    }

    public GraphicsDevice Device { get; }

    public void Paint(AvatarScene scene, AvatarMotion motion, AvatarFrameRequest r, byte[] into)
    {
        var (view, projection, eye) = AvatarStage.Build(scene.Model, r.Variant, r.FaceCrop, r.Width, r.Height);
        var pieces = scene.Pieces.Where(p => scene.Model.Shows(p.Is, r.Config)).ToArray();
        foreach (var p in pieces) Shape(p, motion);
        var (big, small) = Targets(r.Width, r.Height);

        // what the light sees
        var (middle, reach) = (scene.Model.Center, scene.Model.Size.Length() / 2 + 0.05f);
        if (r.Variant == AvatarVariant.Bust || r.FaceCrop) (middle, reach) = (motion.Place("head"), 0.62f);
        var lightView = Matrix4x4.CreateLookAt(middle + Light * (reach + 1), middle, Vector3.UnitY);
        var seen = lightView * Matrix4x4.CreateOrthographic(reach * 2, reach * 2, 0.05f, reach * 2 + 2);
        Set("LightViewProjection", seen);
        Device.SetRenderTarget(_shadows);
        Device.Clear(Color.White);
        (Device.BlendState, Device.DepthStencilState, Device.RasterizerState) = (BlendState.Opaque, DepthStencilState.Default, Both);
        _effect.CurrentTechnique = _effect.Techniques["Caster_"];
        foreach (var p in pieces.Where(p => p.Is.Role is not ("lines" or "glint" or "eyewhite" or "eyes" or "mouth") && p.Is.Material.Alpha != "BLEND")) Draw(scene, motion, p);

        Device.SetRenderTarget(big);
        Device.Clear(Color.Transparent);
        for (var i = 0; i < 5; i++) Device.SamplerStates[i] = i == 4 ? SamplerState.PointClamp : SamplerState.AnisotropicWrap;
        Set("ViewProjection", view * projection);
        _effect.Parameters["Eye"].SetValue((X.Vector3)eye);
        _effect.Parameters["Light"].SetValue((X.Vector3)Light);
        _effect.Parameters["Night"].SetValue(r.IsNight ? 0.93f : 1f);
        _effect.Parameters["Shadows"].SetValue(_shadows);
        _effect.Parameters["ShadowStep"].SetValue(1.1f / ShadowSize);
        _effect.Parameters["Opacity"].SetValue(1f);
        _effect.Parameters["HairMiddle"]?.SetValue(motion.Place("head").Y + 0.10f);
        // a line must not get thinner than a dot of the picture can show
        var metre = 2 * MathF.Tan(0.15f) * eye.Z / r.Height;
        var least = metre * 0.62f;

        (Device.BlendState, Device.DepthStencilState) = (BlendState.Opaque, DepthStencilState.Default);
        _effect.CurrentTechnique = _effect.Techniques["Lines_"];
        Device.RasterizerState = Back;
        foreach (var p in pieces.Where(p => p.Is.Material.Outline > 0 && p.Is.Material.Alpha != "BLEND" && p.Is.Role is not ("lines" or "glint" or "eyewhite" or "eyes" or "mouth")))
        {
            _effect.Parameters["LineWidth"].SetValue(Math.Max(p.Is.Material.Outline, least));
            Look(scene, p.Is, r);
            Draw(scene, motion, p);
        }
        _effect.CurrentTechnique = _effect.Techniques["Figure_"];
        foreach (var p in pieces)
        {
            var blend = p.Is.Material.Alpha == "BLEND";
            Device.BlendState = BlendState.AlphaBlend;                   // also for solid things: the soft edge of a lock lies over what is behind it
            Device.DepthStencilState = blend ? OnlyLook : DepthStencilState.Default;
            Device.RasterizerState = p.Is.Material.TwoSided || p.Is.Role is "hair" ? Both : Front;
            Look(scene, p.Is, r);
            Draw(scene, motion, p);
        }

        Device.SetRenderTarget(small);
        Device.Clear(Color.Transparent);
        _batch.Begin(SpriteSortMode.Immediate, BlendState.Opaque, SamplerState.LinearClamp, DepthStencilState.None, RasterizerState.CullNone);
        _batch.Draw(big, new X.Rectangle(0, 0, r.Width, r.Height), Color.White);
        _batch.End();
        Device.SetRenderTarget(null);
        small.GetData(into);
    }

    private (RenderTarget2D, RenderTarget2D) Targets(int w, int h)
    {
        if (_targets.TryGetValue((w, h), out var t)) return t;
        if (_targets.Count > 12) { foreach (var (a, b) in _targets.Values) { a.Dispose(); b.Dispose(); } _targets.Clear(); }
        var times = Math.Max(w, h) <= 1100 ? 2 : 1;
        return _targets[(w, h)] = (new RenderTarget2D(Device, w * times, h * times, false, SurfaceFormat.Color, DepthFormat.Depth24, 4, RenderTargetUsage.DiscardContents),
                                   new RenderTarget2D(Device, w, h, false, SurfaceFormat.Color, DepthFormat.None));
    }

    private void Draw(AvatarScene scene, AvatarMotion motion, AvatarScene.Piece p)
    {
        motion.Joints(p.Is, _joints);
        for (var i = 0; i < p.Is.Palette.Length * 3; i++) _rows[i] = _joints[i];
        _effect.Parameters["Joints"].SetValue(_rows);
        if (_effect.CurrentTechnique.Name == "Caster_")
        {
            _effect.Parameters["Picture"].SetValue(scene.Picture(p.Is.Material.Texture) ?? _white);
            _effect.Parameters["Color"].SetValue((X.Vector4)p.Is.Material.Color);
        }
        Device.SetVertexBuffer(p.Points);
        Device.Indices = p.Corners;
        _effect.CurrentTechnique.Passes[0].Apply();
        Device.DrawIndexedPrimitives(PrimitiveType.TriangleList, 0, 0, p.Is.Indices.Length / 3);
    }

    private void Look(AvatarScene scene, LoadedPrimitive p, AvatarFrameRequest r)
    {
        var m = p.Material;
        void F(string n, float v) => _effect.Parameters[n].SetValue(v);
        void V(string n, Vector3 v) => _effect.Parameters[n].SetValue((X.Vector3)v);
        void T(string n, int i, Texture2D other) => _effect.Parameters[n].SetValue(scene.Picture(i) ?? other);
        _effect.Parameters["Color"].SetValue((X.Vector4)m.Color);
        T("Picture", m.Texture, _white);
        T("ShadeOf", m.ShadeTexture, _white);
        F("OwnShade", m.ShadeTexture >= 0 && m.ShadeTexture != m.Texture ? 1 : 0);
        T("Occlusion", m.Occlusion, _white);

        // the outfit: a mask says where which colour goes; without one hair, eyes and skin are dyed as a whole
        var c = r.Config;
        static Vector3 Dye(string hex, string from) => Vector3.Clamp(AvatarCamera.Hex(hex, X.Vector3.One).ToNumerics() / Vector3.Max(AvatarCamera.Hex(from, X.Vector3.One).ToNumerics(), new(0.04f)), new(0.2f), new(3f));
        var (main, second) = AvatarConfig.ClothForOutfit(c.OutfitId);
        var (mainWas, secondWas) = AvatarConfig.ClothForOutfit(AvatarConfig.DefaultOutfitId);
        var whole = p.Role switch
        {
            "hair" => Dye(c.HairColorHex, AvatarConfig.DefaultHairColor), "eyes" => Dye(c.EyeColorHex, AvatarConfig.DefaultEyeColor), "skin" => Dye(c.SkinColorHex, AvatarConfig.DefaultSkinColor),
            "accent" when m.Mask < 0 => Dye(c.AccentColorHex, AvatarConfig.DefaultAccentColor), _ => Vector3.One,
        };
        T("Mask", m.Mask, _white);
        V("TintMain", m.Mask >= 0 ? Dye(main, mainWas) : whole);
        V("TintSecond", m.Mask >= 0 ? Dye(second, secondWas) : Vector3.One);
        V("TintThird", m.Mask >= 0 ? Dye(c.AccentColorHex, AvatarConfig.DefaultAccentColor) : Vector3.One);

        V("Shade", m.Shade); F("Shift", m.Shift); F("Toony", m.Toony);
        F("Cutoff", m.Alpha == "MASK" ? m.Cutoff : m.Alpha == "BLEND" ? 0.004f : -1);
        V("LineColor", m.OutlineColor); V("Glow", m.Emission);
        F("Occluded", m.Occlusion >= 0 ? 0.85f : 0);
        F("Ring", p.Role == "hair" ? 0.85f : 0);
        F("Warmth", p.Role == "skin" ? 1 : 0);
        var flat = p.Role is "lines" or "glint" or "eyewhite" or "eyes" or "mouth";
        F("Shadowed", flat ? 0.2f : p.Role == "skin" ? 0.62f : 1);
        V("Rim", flat ? Vector3.Zero : p.Role == "skin" ? new(0.05f, 0.04f, 0.08f) : new(0.13f, 0.13f, 0.24f));
        if (flat) { F("Shift", 0.9f); F("Occluded", 0); }
    }

    private static void Shape(AvatarScene.Piece p, AvatarMotion motion)
    {
        if (p.Is.Morphs.Length == 0 || !motion.Shapes.TryGetValue(p.Is.Mesh, out var much)) return;
        var same = true;
        for (var i = 0; i < p.Shown.Length; i++) if (Math.Abs(p.Shown[i] - much[i]) > 0.001f) { same = false; break; }
        if (same) return;
        Array.Copy(p.Rest, p.Now, p.Rest.Length);
        for (var i = 0; i < p.Shown.Length; i++)
        {
            p.Shown[i] = much[i];
            if (much[i] <= 0) continue;
            var m = p.Is.Morphs[i];
            for (var k = 0; k < m.At.Length; k++)
            {
                ref var c = ref p.Now[m.At[k]];
                c.At += m.Move[k] * much[i];
                c.Normal += m.Turn[k] * much[i];
            }
        }
        ((DynamicVertexBuffer)p.Points).SetData(p.Now, 0, p.Now.Length, SetDataOptions.Discard);
    }

    private void Set(string name, Matrix4x4 m) => _effect.Parameters[name].SetValue((X.Matrix)m);

    public void Dispose()
    {
        foreach (var (a, b) in _targets.Values) { a.Dispose(); b.Dispose(); }
        foreach (var d in (IDisposable[])[_effect, _shadows, _white, _black, _batch]) d.Dispose();
    }
}
