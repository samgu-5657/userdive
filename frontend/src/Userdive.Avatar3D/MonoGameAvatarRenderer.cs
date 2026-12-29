using System.Collections.Concurrent;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;
using Userdive.App.Controls;
using Userdive.App.Controls.Avatar;

namespace Userdive.Avatar3D;

/// <summary>
/// Offscreen MonoGame (DesktopGL, .NET 10) renderer implementing IAvatar3DRenderer.
/// Renders full.vrm/bust.vrm (or .glb) inside a hidden GraphicsDevice with stylized
/// Live2D-like cel shading, soft rim lighting, and an inverted-hull outline pass.
/// All OpenGL/MonoGame calls run on a dedicated single render thread.
/// </summary>
public sealed class MonoGameAvatarRenderer : IAvatar3DRenderer
{
    private readonly string _assetRoot;
    private readonly GpuProbeResult _probe;
    private readonly BlockingCollection<RenderJob> _jobs = new();
    private readonly Dictionary<string, LoadedAvatarModel> _models = new(StringComparer.OrdinalIgnoreCase);
    private readonly Dictionary<string, (string Key, AvatarFrame Frame)> _cache = new(StringComparer.Ordinal);
    private Thread? _worker;
    private volatile bool _disposed;
    private volatile bool _gpuAvailable;
    private string _backendName;
    private string _fallbackReason;

    public MonoGameAvatarRenderer(string? assetRoot = null)
    {
        _assetRoot = assetRoot ?? AppContext.BaseDirectory;
        _probe = GpuProbe.Check();
        _gpuAvailable = _probe.Available;
        _backendName = _probe.Available ? $"MonoGame DesktopGL / {_probe.AdapterName}" : "MonoGame DesktopGL";
        _fallbackReason = _probe.Reason;
        if (_gpuAvailable)
        {
            _worker = new Thread(WorkerLoop) { IsBackground = true, Name = "Userdive.Avatar3D.Render" };
            _worker.Start();
        }
    }

    public bool IsGpuAvailable => _gpuAvailable && !_disposed;
    public string BackendName => _backendName;
    public string FallbackReason => _fallbackReason;

    public bool TryRender(AvatarFrameRequest request, out AvatarFrame frame)
    {
        frame = default;
        if (!IsGpuAvailable || request.Width <= 0 || request.Height <= 0) return false;

        var cacheKey = BuildCacheKey(request);
        lock (_cache)
        {
            if (_cache.TryGetValue(SlotKey(request), out var cached) && cached.Key == cacheKey)
            {
                frame = cached.Frame;
                return frame.IsValid;
            }
        }

        var job = new RenderJob(request);
        if (_jobs.IsAddingCompleted) return false;
        try { _jobs.Add(job); }
        catch (InvalidOperationException) { return false; }

        if (!job.Done.Wait(TimeSpan.FromSeconds(2)) || !job.Success)
            return false;

        frame = job.Frame;
        lock (_cache) _cache[SlotKey(request)] = (cacheKey, frame);
        return frame.IsValid;
    }

    public string ResolveModelPath(AvatarConfig config, AvatarVariant variant)
    {
        var configured = config.ModelPathFor(variant);
        var candidates = new List<string>();
        if (!string.IsNullOrWhiteSpace(configured))
        {
            candidates.Add(Path.IsPathRooted(configured) ? configured : Path.Combine(_assetRoot, configured));
            candidates.Add(Path.ChangeExtension(candidates[^1], ".glb"));
        }
        var stem = variant.FileStem();
        candidates.Add(Path.Combine(_assetRoot, "assets", "avatar", $"{stem}.vrm"));
        candidates.Add(Path.Combine(_assetRoot, "assets", "avatar", $"{stem}.glb"));
        foreach (var c in candidates)
            if (File.Exists(c)) return c;
        return candidates[0];
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;
        _jobs.CompleteAdding();
        _worker?.Join(TimeSpan.FromSeconds(1));
        _jobs.Dispose();
    }

    private void WorkerLoop()
    {
        GameWindow? hostWindow = null;
        GraphicsDevice? device = null;
        BasicEffect? effect = null;
        RenderTarget2D? target = null;
        var gpuMeshes = new Dictionary<string, List<GpuMesh>>(StringComparer.OrdinalIgnoreCase);

        try
        {
            using var game = new HiddenHostGame();
            hostWindow = game.Window;
            device = game.GraphicsDevice;
            if (device is null)
            {
                MarkUnavailable("无法创建 MonoGame 图形设备");
                return;
            }
            _backendName = $"MonoGame DesktopGL / {device.Adapter?.Description ?? _probe.AdapterName}";
            effect = new BasicEffect(device)
            {
                TextureEnabled = false,
                VertexColorEnabled = false,
                LightingEnabled = true,
                PreferPerPixelLighting = true,
            };

            foreach (var job in _jobs.GetConsumingEnumerable())
            {
                if (_disposed) break;
                try
                {
                    var req = job.Request;
                    var path = ResolveModelPath(req.Config, req.Variant);
                    if (!gpuMeshes.TryGetValue(path, out var meshes))
                    {
                        var loaded = LoadModelCached(path);
                        if (loaded is null)
                        {
                            job.Complete(false, default);
                            continue;
                        }
                        meshes = UploadMeshes(device, loaded);
                        gpuMeshes[path] = meshes;
                    }

                    if (target is null || target.Width != req.Width || target.Height != req.Height)
                    {
                        target?.Dispose();
                        target = new RenderTarget2D(device, req.Width, req.Height, false, SurfaceFormat.Color, DepthFormat.Depth24Stencil8);
                    }

                    var model = _models[path];
                    RenderFrame(device, effect, target, model, meshes, req);
                    var raw = new Color[req.Width * req.Height];
                    target.GetData(raw);
                    var rgba = ToPremultipliedRgba(raw);
                    job.Complete(true, new AvatarFrame(req.Width, req.Height, rgba));
                }
                catch (Exception e)
                {
                    System.Diagnostics.Debug.WriteLine($"Avatar3D frame error: {e.Message}");
                    job.Complete(false, default);
                }
            }
        }
        catch (Exception e)
        {
            MarkUnavailable($"3D 渲染设备初始化失败：{e.Message}");
            while (_jobs.TryTake(out var pending)) pending.Complete(false, default);
        }
        finally
        {
            foreach (var list in gpuMeshes.Values)
                foreach (var m in list)
                    m.Dispose();
            target?.Dispose();
            effect?.Dispose();
            _ = hostWindow;
        }
    }

    private void MarkUnavailable(string reason)
    {
        _gpuAvailable = false;
        _fallbackReason = reason;
    }

    private LoadedAvatarModel? LoadModelCached(string path)
    {
        if (_models.TryGetValue(path, out var existing)) return existing;
        var loaded = VrmModelLoader.TryLoad(path);
        if (loaded is not null) _models[path] = loaded;
        return loaded;
    }

    private static List<GpuMesh> UploadMeshes(GraphicsDevice device, LoadedAvatarModel model)
    {
        var list = new List<GpuMesh>(model.Primitives.Count);
        var outlineThickness = MathF.Max(0.002f, model.Size.Y * 0.0032f);
        foreach (var prim in model.Primitives)
        {
            var verts = new VertexPositionNormalTexture[prim.Positions.Length];
            var outlineVerts = new VertexPositionNormalTexture[prim.Positions.Length];
            var min = new Vector3(float.MaxValue);
            var max = new Vector3(float.MinValue);
            for (var i = 0; i < verts.Length; i++)
            {
                var pos = prim.Positions[i];
                var norm = prim.Normals[i];
                verts[i] = new VertexPositionNormalTexture(pos, norm, prim.TexCoords[i]);
                outlineVerts[i] = new VertexPositionNormalTexture(pos + norm * outlineThickness, norm, prim.TexCoords[i]);
                min = Vector3.Min(min, pos);
                max = Vector3.Max(max, pos);
            }
            var vb = new VertexBuffer(device, VertexPositionNormalTexture.VertexDeclaration, verts.Length, BufferUsage.WriteOnly);
            vb.SetData(verts);
            var ovb = new VertexBuffer(device, VertexPositionNormalTexture.VertexDeclaration, outlineVerts.Length, BufferUsage.WriteOnly);
            ovb.SetData(outlineVerts);
            var ib = new IndexBuffer(device, IndexElementSize.ThirtyTwoBits, prim.Indices.Length, BufferUsage.WriteOnly);
            ib.SetData(prim.Indices);
            list.Add(new GpuMesh(prim.Role, prim.BaseColor, (min + max) * 0.5f, vb, ovb, ib, prim.Indices.Length / 3));
        }
        return list;
    }

    private static void RenderFrame(
        GraphicsDevice device,
        BasicEffect effect,
        RenderTarget2D target,
        LoadedAvatarModel model,
        List<GpuMesh> meshes,
        AvatarFrameRequest req)
    {
        device.SetRenderTarget(target);
        device.Clear(Color.Transparent);
        device.DepthStencilState = DepthStencilState.Default;
        device.BlendState = BlendState.Opaque;

        var (view, proj) = AvatarCamera.Build(model, req.Variant, req.FaceCrop, req.Width, req.Height);
        var p = req.Pose;
        var yaw = p.Look.X * 0.22f + MathF.Sin(p.Time * 0.65f) * 0.025f * p.Life;
        var pitch = p.Look.Y * 0.14f;
        var roll = p.Tilt * 0.7f;
        var bob = MathF.Sin(p.Time * 1.7f) * 0.012f * p.Life + p.Hop * 0.18f;
        var pivot = model.Center;
        var world = Matrix.CreateTranslation(-pivot)
                  * Matrix.CreateFromYawPitchRoll(yaw, pitch, roll)
                  * Matrix.CreateTranslation(pivot + new Vector3(0f, bob, 0f));

        // Stylized soft 3-point lighting matching Live2D brightness and Userdive's #5B4BFF accent rim.
        var night = req.IsNight ? 0.85f : 1.0f;
        effect.View = view;
        effect.Projection = proj;
        effect.World = world;
        effect.AmbientLightColor = new Vector3(0.76f, 0.78f, 0.86f) * night;
        effect.DirectionalLight0.Enabled = true;
        effect.DirectionalLight0.Direction = Vector3.Normalize(new Vector3(-0.35f, -0.45f, -0.82f));
        effect.DirectionalLight0.DiffuseColor = new Vector3(0.45f, 0.43f, 0.48f) * night;
        effect.DirectionalLight0.SpecularColor = new Vector3(0.14f, 0.14f, 0.20f);
        effect.DirectionalLight1.Enabled = true;
        effect.DirectionalLight1.Direction = Vector3.Normalize(new Vector3(0.65f, 0.25f, -0.4f));
        effect.DirectionalLight1.DiffuseColor = new Vector3(0.24f, 0.25f, 0.36f);
        effect.DirectionalLight2.Enabled = true;
        effect.DirectionalLight2.Direction = Vector3.Normalize(new Vector3(0.0f, 0.35f, 0.9f));
        effect.DirectionalLight2.DiffuseColor = new Vector3(0.35f, 0.30f, 0.85f) * (req.IsNight ? 0.9f : 0.45f);

        var hairColor = AvatarCamera.ParseHex(req.Config.HairColorHex, new Color(123, 120, 216));
        var accentColor = AvatarCamera.ParseHex(req.Config.AccentColorHex, new Color(91, 75, 255));
        var skinColor = AvatarCamera.ParseHex(req.Config.SkinColorHex, new Color(255, 242, 236));
        var eyeColor = AvatarCamera.ParseHex(req.Config.EyeColorHex, new Color(92, 104, 226));

        // Pass 1: normal-extruded inverted-hull outline for crisp 2D/Live2D silhouette clarity.
        device.RasterizerState = RasterizerState.CullClockwise;
        var prevAmbient = effect.AmbientLightColor;
        effect.LightingEnabled = false;
        effect.DiffuseColor = new Vector3(0.086f, 0.106f, 0.20f); // #161B33 ink outline
        effect.World = world;
        foreach (var mesh in meshes)
        {
            if (mesh.Role is "eyes" or "mouth") continue;
            DrawMesh(device, effect, mesh, useOutline: true);
        }

        // Pass 2: cel-inspired lit body pass.
        device.RasterizerState = RasterizerState.CullCounterClockwise;
        effect.LightingEnabled = true;
        effect.AmbientLightColor = prevAmbient;
        effect.World = world;
        foreach (var mesh in meshes)
        {
            var tint = mesh.Role switch
            {
                "hair" => hairColor.ToVector3(),
                "accent" => accentColor.ToVector3(),
                "skin" => skinColor.ToVector3(),
                "eyes" => eyeColor.ToVector3(),
                _ => new Vector3(mesh.BaseColor.X, mesh.BaseColor.Y, mesh.BaseColor.Z),
            };
            var localWorld = world;
            if (mesh.Role == "eyes" && p.Blink > 0.05f)
            {
                var scaleY = MathF.Max(0.12f, 1f - p.Blink * 0.88f);
                localWorld = Matrix.CreateTranslation(-mesh.BoundsCenter)
                           * Matrix.CreateScale(1f, scaleY, 1f)
                           * Matrix.CreateTranslation(mesh.BoundsCenter)
                           * world;
            }
            else if (mesh.Role == "mouth" && p.Talk > 0.05f)
            {
                var scaleY = 1f + p.Talk * 1.4f;
                localWorld = Matrix.CreateTranslation(-mesh.BoundsCenter)
                           * Matrix.CreateScale(1f, scaleY, 1f)
                           * Matrix.CreateTranslation(mesh.BoundsCenter)
                           * world;
            }
            effect.World = localWorld;
            effect.DiffuseColor = tint;
            DrawMesh(device, effect, mesh, useOutline: false);
        }
        device.SetRenderTarget(null);
    }

    private static void DrawMesh(GraphicsDevice device, BasicEffect effect, GpuMesh mesh, bool useOutline)
    {
        device.SetVertexBuffer(useOutline ? mesh.OutlineVertices : mesh.Vertices);
        device.Indices = mesh.Indices;
        foreach (var pass in effect.CurrentTechnique.Passes)
        {
            pass.Apply();
            device.DrawIndexedPrimitives(PrimitiveType.TriangleList, 0, 0, mesh.PrimitiveCount);
        }
    }

    private static byte[] ToPremultipliedRgba(Color[] colors)
    {
        var bytes = new byte[colors.Length * 4];
        for (var i = 0; i < colors.Length; i++)
        {
            var c = colors[i];
            var a = c.A;
            var at = i * 4;
            bytes[at] = (byte)(c.R * a / 255);
            bytes[at + 1] = (byte)(c.G * a / 255);
            bytes[at + 2] = (byte)(c.B * a / 255);
            bytes[at + 3] = a;
        }
        return bytes;
    }

    private static string SlotKey(AvatarFrameRequest req) =>
        $"{req.Variant}|{(req.FaceCrop ? 1 : 0)}|{req.Width}x{req.Height}";

    private static string BuildCacheKey(AvatarFrameRequest req) =>
        $"{req.Config.OutfitId}|{req.Config.HairColorHex}|{req.Config.AccentColorHex}|{req.Config.SkinColorHex}|{req.Config.EyeColorHex}|{req.Look}|{req.IsNight}|{req.Pose.Look.X:F2},{req.Pose.Look.Y:F2}|{req.Pose.Blink:F2}|{req.Pose.Talk:F2}|{req.Pose.Hop:F2}|{req.Pose.Time:F1}";

    private sealed class GpuMesh(string role, Vector4 baseColor, Vector3 boundsCenter, VertexBuffer vertices, VertexBuffer outlineVertices, IndexBuffer indices, int primitiveCount) : IDisposable
    {
        public string Role { get; } = role;
        public Vector4 BaseColor { get; } = baseColor;
        public Vector3 BoundsCenter { get; } = boundsCenter;
        public VertexBuffer Vertices { get; } = vertices;
        public VertexBuffer OutlineVertices { get; } = outlineVertices;
        public IndexBuffer Indices { get; } = indices;
        public int PrimitiveCount { get; } = primitiveCount;
        public void Dispose()
        {
            Vertices.Dispose();
            OutlineVertices.Dispose();
            Indices.Dispose();
        }
    }

    private sealed class RenderJob(AvatarFrameRequest request)
    {
        public AvatarFrameRequest Request { get; } = request;
        public ManualResetEventSlim Done { get; } = new(false);
        public bool Success { get; private set; }
        public AvatarFrame Frame { get; private set; }

        public void Complete(bool ok, AvatarFrame frame)
        {
            Success = ok;
            Frame = frame;
            Done.Set();
        }
    }

    private sealed class HiddenHostGame : Game
    {
        private readonly GraphicsDeviceManager _gdm;

        public HiddenHostGame()
        {
            _gdm = new GraphicsDeviceManager(this)
            {
                PreferredBackBufferWidth = 64,
                PreferredBackBufferHeight = 64,
                GraphicsProfile = GraphicsProfile.HiDef,
                PreferMultiSampling = true,
            };
            Window.IsBorderless = true;
            RunOneFrame();
        }

        protected override void Initialize()
        {
            base.Initialize();
            SuppressDraw();
        }
    }
}
