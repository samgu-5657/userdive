using Userdive.App.Controls.Avatar;
using Userdive.Avatar3D;

namespace Userdive.Tests;

public sealed class Avatar3DTests
{
    private static string AssetPath(string file) => Path.Combine(AppContext.BaseDirectory, "assets", "avatar", file);

    [Fact]
    public void Full_and_bust_vrm_and_glb_assets_load_with_mit_terms_and_separate_geometry()
    {
        var full = VrmModelLoader.TryLoad(AssetPath("full.vrm"));
        var bust = VrmModelLoader.TryLoad(AssetPath("bust.vrm"));
        var fullGlb = VrmModelLoader.TryLoad(AssetPath("full.glb"));
        var bustGlb = VrmModelLoader.TryLoad(AssetPath("bust.glb"));

        Assert.NotNull(full);
        Assert.NotNull(bust);
        Assert.NotNull(fullGlb);
        Assert.NotNull(bustGlb);

        Assert.Equal("1.0", full.Metadata.SpecVersion);
        Assert.Equal("1.0", bust.Metadata.SpecVersion);
        Assert.Contains("MIT", full.Metadata.License, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("MIT", bust.Metadata.License, StringComparison.OrdinalIgnoreCase);

        // Full model reaches the floor; bust variant strictly omits lower-body geometry.
        Assert.True(full.BoundsMin.Y < 0.1f, $"Expected full.vrm near floor, got minY={full.BoundsMin.Y}");
        Assert.True(bust.BoundsMin.Y > 0.8f, $"Expected bust.vrm waist-up only, got minY={bust.BoundsMin.Y}");
        Assert.Contains(full.Primitives, p => p.Name == "Legs");
        Assert.Contains(full.Primitives, p => p.Name == "OutfitSkirt");
        Assert.DoesNotContain(bust.Primitives, p => p.Name == "Legs");
        Assert.DoesNotContain(bust.Primitives, p => p.Name == "OutfitSkirt");

        // All essential part roles classified cleanly for shared palette overrides.
        foreach (var role in new[] { "hair", "skin", "eyes", "mouth", "accent", "outfit" })
        {
            Assert.Contains(full.Primitives, p => p.Role == role);
            Assert.Contains(bust.Primitives, p => p.Role == role);
        }
    }

    [Fact]
    public void Camera_framing_produces_finite_matrices_for_full_bust_and_face()
    {
        var full = VrmModelLoader.TryLoad(AssetPath("full.vrm"))!;
        var bust = VrmModelLoader.TryLoad(AssetPath("bust.vrm"))!;

        foreach (var (model, variant, faceCrop, w, h) in new[]
        {
            (full, AvatarVariant.Full, false, 430, 628),
            (bust, AvatarVariant.Bust, false, 160, 160),
            (bust, AvatarVariant.Bust, true, 48, 48),
        })
        {
            var (view, proj) = AvatarCamera.Build(model, variant, faceCrop, w, h);
            Assert.False(float.IsNaN(view.M43) || float.IsInfinity(view.M43));
            Assert.False(float.IsNaN(proj.M11) || float.IsInfinity(proj.M11));
        }
    }

    [Fact]
    public void Gpu_probe_and_renderer_fall_back_when_forced_live2d()
    {
        var prev = Environment.GetEnvironmentVariable("USERDIVE_FORCE_LIVE2D");
        try
        {
            Environment.SetEnvironmentVariable("USERDIVE_FORCE_LIVE2D", "1");
            var probe = GpuProbe.Check();
            Assert.False(probe.Available);
            Assert.Contains("USERDIVE_FORCE_LIVE2D", probe.Reason);

            using var renderer = new MonoGameAvatarRenderer(AppContext.BaseDirectory);
            Assert.False(renderer.IsGpuAvailable);
            Assert.False(renderer.TryRender(
                new AvatarFrameRequest(new AvatarConfig(), AvatarVariant.Bust, false, "off", default, 64, 64, 0, false),
                out _));
        }
        finally
        {
            Environment.SetEnvironmentVariable("USERDIVE_FORCE_LIVE2D", prev);
        }
    }
}
