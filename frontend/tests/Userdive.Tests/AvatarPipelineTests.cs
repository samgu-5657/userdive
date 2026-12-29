using Avalonia;
using Avalonia.Controls;
using Avalonia.Headless.XUnit;
using Avalonia.Styling;
using Userdive.App.Controls;
using Userdive.App.Controls.Avatar;
using Userdive.App.Models;

namespace Userdive.Tests;

public sealed class AvatarPipelineTests
{
    private sealed class Fake3DRenderer(bool gpuAvailable, bool renderOk = true, string reason = "测试模拟无显卡加速") : IAvatar3DRenderer
    {
        public bool IsGpuAvailable { get; set; } = gpuAvailable;
        public string BackendName => "FakeMonoGame3D";
        public string FallbackReason => IsGpuAvailable ? "" : reason;
        public List<AvatarFrameRequest> Requests { get; } = [];
        public bool RenderOk { get; set; } = renderOk;

        public bool TryRender(AvatarFrameRequest request, out AvatarFrame frame)
        {
            Requests.Add(request);
            if (!IsGpuAvailable || !RenderOk)
            {
                frame = default;
                return false;
            }
            var pixels = new byte[request.Width * request.Height * 4];
            for (var i = 0; i < pixels.Length; i += 4)
            {
                pixels[i] = 91;      // R (#5B4BFF accent)
                pixels[i + 1] = 75;  // G
                pixels[i + 2] = 255; // B
                pixels[i + 3] = 255; // A
            }
            frame = new AvatarFrame(request.Width, request.Height, pixels);
            return true;
        }

        public void Dispose() { }
    }

    private static IDisposable IsolatePipeline()
    {
        var prevRenderer = AvatarPipeline.Renderer3D;
        var prevMode = AvatarPipeline.Mode;
        var prevConfig = AvatarPipeline.Config;
        var prevOutfit = Wardrobe.Worn;
        return new Scope(() =>
        {
            AvatarPipeline.Renderer3D = prevRenderer;
            AvatarPipeline.Mode = prevMode;
            AvatarPipeline.ApplyConfig(prevConfig);
            Wardrobe.Worn = prevOutfit;
        });
    }

    private sealed class Scope(Action onDispose) : IDisposable
    {
        public void Dispose() => onDispose();
    }

    [Fact]
    public void Part_maps_to_expected_variant_and_face_crop()
    {
        Assert.Equal(AvatarVariant.Full, AvatarVariantMap.FromPart("full"));
        Assert.Equal(AvatarVariant.Bust, AvatarVariantMap.FromPart("bust"));
        Assert.Equal(AvatarVariant.Bust, AvatarVariantMap.FromPart("face"));
        Assert.False(AvatarVariantMap.IsFaceCrop("full"));
        Assert.False(AvatarVariantMap.IsFaceCrop("bust"));
        Assert.True(AvatarVariantMap.IsFaceCrop("face"));
        Assert.Equal("full", AvatarVariant.Full.FileStem());
        Assert.Equal("bust", AvatarVariant.Bust.FileStem());
    }

    [Fact]
    public void Shared_config_round_trips_json_without_reflection()
    {
        var cfg = new AvatarConfig
        {
            OutfitId = "star",
            HairColorHex = "#6C5BD8",
            AccentColorHex = "#5B4BFF",
            SkinColorHex = "#FFF2EC",
            EyeColorHex = "#6855E8",
            FullModelPath = "assets/avatar/full.vrm",
            BustModelPath = "assets/avatar/bust.vrm",
        };
        cfg.Parts["hair"] = "long_wave_01";
        cfg.Parts["accessory"] = "shell_pin";

        var restored = AvatarConfig.FromJsonString(cfg.ToJson());
        Assert.True(cfg.Matches(restored));
        Assert.Equal("assets/avatar/full.vrm", restored.ModelPathFor(AvatarVariant.Full));
        Assert.Equal("assets/avatar/bust.vrm", restored.ModelPathFor(AvatarVariant.Bust));
    }

    [Fact]
    public void Auto_fallback_triggers_without_gpu_and_manual_toggle_keeps_outfit()
    {
        using var _ = IsolatePipeline();
        using var fake = new Fake3DRenderer(gpuAvailable: false);
        AvatarPipeline.Renderer3D = fake;
        AvatarPipeline.Mode = AvatarRenderMode.Auto;

        Assert.Equal(ActiveAvatarBackend.Live2D, AvatarPipeline.ActiveBackend);
        Assert.Contains("自动回退", AvatarPipeline.StatusText);

        var settings = new SettingsModel(new Recorder());
        settings.Outfit = Wardrobe.Find("cloud");
        Assert.Equal("cloud", AvatarPipeline.Config.OutfitId);

        // GPU becomes available -> auto switches to 3D keeping the same outfit
        fake.IsGpuAvailable = true;
        Assert.Equal(ActiveAvatarBackend.MonoGame3D, AvatarPipeline.ActiveBackend);
        Assert.Equal("cloud", AvatarPipeline.Config.OutfitId);

        // Manual switch to Live2D keeps outfit and modular parts intact
        AvatarPipeline.SetPart("hair", "wavy_02");
        settings.AvatarModeLabel = "Live2D";
        Assert.Equal(ActiveAvatarBackend.Live2D, AvatarPipeline.ActiveBackend);
        Assert.Contains("手动切换", AvatarPipeline.StatusText);
        Assert.Equal("cloud", Wardrobe.Worn.Id);
        Assert.Equal("cloud", AvatarPipeline.Config.OutfitId);
        Assert.Equal("wavy_02", AvatarPipeline.Config.Parts["hair"]);

        // Switch back to Auto -> 3D resumes with identical config
        settings.AvatarModeLabel = "自动";
        Assert.Equal(ActiveAvatarBackend.MonoGame3D, AvatarPipeline.ActiveBackend);
        Assert.Equal("cloud", AvatarPipeline.Config.OutfitId);
        Assert.Equal("wavy_02", AvatarPipeline.Config.Parts["hair"]);
    }

    [AvaloniaFact]
    public void Figure_requests_full_and_bust_variants_and_falls_back_on_render_failure()
    {
        using var _ = IsolatePipeline();
        using var fake = new Fake3DRenderer(gpuAvailable: true, renderOk: true);
        AvatarPipeline.Renderer3D = fake;
        AvatarPipeline.Mode = AvatarRenderMode.Auto;
        AvatarPipeline.SetOutfit("blossom");

        var panel = new StackPanel
        {
            Children =
            {
                new Figure { Part = "full", Look = "speaking", IsCalm = true, Width = 180, Height = 260 },
                new Figure { Part = "bust", Look = "listening", IsCalm = true, Width = 120, Height = 120 },
                new Figure { Part = "face", Look = "off", IsCalm = true, Width = 48, Height = 48 },
            },
        };
        var window = new Window { Width = 400, Height = 500, Content = panel, RequestedThemeVariant = ThemeVariant.Light };
        window.Show();
        Pictures.Shoot(window, "Avatar3D-Fake");
        window.Close();

        Assert.Contains(fake.Requests, r => r.Variant == AvatarVariant.Full && !r.FaceCrop && r.Config.OutfitId == "blossom");
        Assert.Contains(fake.Requests, r => r.Variant == AvatarVariant.Bust && !r.FaceCrop && r.Config.OutfitId == "blossom");
        Assert.Contains(fake.Requests, r => r.Variant == AvatarVariant.Bust && r.FaceCrop && r.Config.OutfitId == "blossom");

        // Now simulate per-frame 3D render failure: must not throw, falls back to Live2D smoothly
        fake.RenderOk = false;
        var fallbackWindow = new Window
        {
            Width = 220,
            Height = 220,
            Content = new Figure { Part = "bust", Look = "ask", IsCalm = true, Width = 160, Height = 160 },
        };
        fallbackWindow.Show();
        Pictures.Shoot(fallbackWindow, "Avatar3D-Fallback");
        fallbackWindow.Close();
    }
}
