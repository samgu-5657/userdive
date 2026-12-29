namespace Userdive.App.Controls.Avatar;

/// <summary>
/// Coordinates the shared AvatarConfig, GPU availability detection, automatic Live2D fallback,
/// and manual 3D/Live2D switching across every Figure in the application.
/// </summary>
public static class AvatarPipeline
{
    private static readonly Lock Gate = new();
    private static IAvatar3DRenderer? _renderer;
    private static AvatarRenderMode _mode = AvatarRenderMode.Auto;
    private static AvatarConfig _config = new();
    private static bool _syncingWardrobe;

    static AvatarPipeline()
    {
        _config.OutfitId = Wardrobe.Worn.Id;
        var palette = AvatarConfig.PaletteForOutfit(_config.OutfitId);
        (_config.HairColorHex, _config.AccentColorHex, _config.EyeColorHex) = palette;
        Wardrobe.Changed += SyncFromWardrobe;
    }

    public static event Action? Changed;
    /// <summary>A newer picture is there for somebody. Comes from the drawing thread.</summary>
    public static event Action? FrameReady;
    private static void Ready() => FrameReady?.Invoke();

    public static IAvatar3DRenderer? Renderer3D
    {
        get { lock (Gate) return _renderer; }
        set
        {
            lock (Gate)
            {
                if (ReferenceEquals(_renderer, value)) return;
                if (_renderer is not null) _renderer.FrameReady -= Ready;
                _renderer = value;
                if (value is not null) value.FrameReady += Ready;
            }
            Changed?.Invoke();
        }
    }

    public static AvatarRenderMode Mode
    {
        get { lock (Gate) return _mode; }
        set
        {
            lock (Gate)
            {
                if (_mode == value) return;
                _mode = value;
            }
            Changed?.Invoke();
        }
    }

    /// <summary>Shared avatar config snapshot used by full, bust, face, and Live2D.</summary>
    public static AvatarConfig Config
    {
        get { lock (Gate) return _config.Clone(); }
    }

    public static bool IsGpuAvailable
    {
        get { lock (Gate) return _renderer is { IsGpuAvailable: true }; }
    }

    public static ActiveAvatarBackend ActiveBackend
    {
        get
        {
            lock (Gate)
            {
                if (_mode == AvatarRenderMode.Live2D) return ActiveAvatarBackend.Live2D;
                return _renderer is { IsGpuAvailable: true }
                    ? ActiveAvatarBackend.MonoGame3D
                    : ActiveAvatarBackend.Live2D;
            }
        }
    }

    public static bool Use3D => ActiveBackend == ActiveAvatarBackend.MonoGame3D;

    /// <summary>Chinese status string shown in Settings to indicate active pipeline and any fallback reason.</summary>
    public static string StatusText
    {
        get
        {
            lock (Gate)
            {
                if (_mode == AvatarRenderMode.Live2D)
                    return "当前：Live2D（已手动切换）";
                if (_renderer is { IsGpuAvailable: true } r)
                    return $"当前：3D（{r.BackendName}）";
                var reason = _renderer?.FallbackReason;
                if (string.IsNullOrWhiteSpace(reason))
                    reason = "当前平台未启用 3D 渲染层";
                return $"当前：Live2D（自动回退：{reason}）";
            }
        }
    }

    /// <summary>Replaces the shared avatar config and keeps Wardrobe.Worn in sync.</summary>
    public static void ApplyConfig(AvatarConfig config)
    {
        ArgumentNullException.ThrowIfNull(config);
        bool changed;
        string outfitId;
        lock (Gate)
        {
            changed = !_config.Matches(config);
            _config = config.Clone();
            outfitId = _config.OutfitId;
        }
        PushOutfitToWardrobe(outfitId);
        if (changed) Changed?.Invoke();
    }

    /// <summary>Updates one outfit (and its matching default palette unless custom colors are kept).</summary>
    public static void SetOutfit(string outfitId, bool updatePalette = true)
    {
        var outfit = Wardrobe.Find(outfitId);
        bool changed;
        lock (Gate)
        {
            changed = _config.OutfitId != outfit.Id;
            _config.OutfitId = outfit.Id;
            if (updatePalette)
            {
                var (hair, accent, eye) = AvatarConfig.PaletteForOutfit(outfit.Id);
                if (_config.HairColorHex != hair || _config.AccentColorHex != accent || _config.EyeColorHex != eye)
                {
                    _config.HairColorHex = hair;
                    _config.AccentColorHex = accent;
                    _config.EyeColorHex = eye;
                    changed = true;
                }
            }
        }
        PushOutfitToWardrobe(outfit.Id);
        if (changed) Changed?.Invoke();
    }

    /// <summary>Updates a modular part slot (e.g. hair, top, accessory) on the shared config.</summary>
    public static void SetPart(string slot, string partId)
    {
        if (string.IsNullOrWhiteSpace(slot)) return;
        lock (Gate)
        {
            if (string.IsNullOrEmpty(partId))
                _config.Parts.Remove(slot);
            else
                _config.Parts[slot] = partId;
        }
        Changed?.Invoke();
    }

    /// <summary>Attempts to render one 3D frame for the requested variant and pose.</summary>
    public static bool TryRender3D(AvatarFrameRequest request, out AvatarFrame frame)
    {
        IAvatar3DRenderer? r;
        AvatarRenderMode mode;
        lock (Gate)
        {
            r = _renderer;
            mode = _mode;
        }
        if (mode == AvatarRenderMode.Live2D || r is not { IsGpuAvailable: true })
        {
            frame = default;
            return false;
        }
        return r.TryRender(request, out frame) && frame.IsValid;
    }

    public static bool IsComing(AvatarFrameRequest request)
    {
        IAvatar3DRenderer? r;
        lock (Gate) r = _mode == AvatarRenderMode.Live2D ? null : _renderer;
        return r?.IsComing(request) ?? false;
    }

    /// <summary>Builds a frame request for one Figure instance using either its own outfit override or the shared config.</summary>
    public static AvatarFrameRequest BuildRequest(
        string part,
        string outfitOverride,
        string look,
        Pose pose,
        int width,
        int height,
        int loud,
        bool isNight,
        object? slot = null)
    {
        var cfg = Config;
        if (!string.IsNullOrEmpty(outfitOverride))
        {
            var outfit = Wardrobe.Find(outfitOverride);
            cfg.OutfitId = outfit.Id;
            var (hair, accent, eye) = AvatarConfig.PaletteForOutfit(outfit.Id);
            cfg.HairColorHex = hair;
            cfg.AccentColorHex = accent;
            cfg.EyeColorHex = eye;
        }
        return new AvatarFrameRequest(
            cfg,
            AvatarVariantMap.FromPart(part),
            AvatarVariantMap.IsFaceCrop(part),
            look,
            pose,
            width,
            height,
            loud,
            isNight) { Slot = slot };
    }

    private static void SyncFromWardrobe()
    {
        if (_syncingWardrobe) return;
        var wornId = Wardrobe.Worn.Id;
        bool changed;
        lock (Gate)
        {
            if (_config.OutfitId == wornId) return;
            _config.OutfitId = wornId;
            var (hair, accent, eye) = AvatarConfig.PaletteForOutfit(wornId);
            _config.HairColorHex = hair;
            _config.AccentColorHex = accent;
            _config.EyeColorHex = eye;
            changed = true;
        }
        if (changed) Changed?.Invoke();
    }

    private static void PushOutfitToWardrobe(string outfitId)
    {
        var outfit = Wardrobe.Find(outfitId);
        if (Wardrobe.Worn == outfit) return;
        _syncingWardrobe = true;
        try { Wardrobe.Worn = outfit; }
        finally { _syncingWardrobe = false; }
    }
}
