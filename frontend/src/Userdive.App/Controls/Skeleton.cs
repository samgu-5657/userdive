using SkiaSharp;

namespace Userdive.App.Controls;

/// <summary>One bone. Parent: what carries it. Joint: where it turns, in pixels of the picture. Least and Most: how far it can go; what the number means
/// is told by the bone (an angle in radians, or a turn from -1 to 1).</summary>
internal readonly record struct Bone(string Name, string Parent, SKPoint Joint, float Least, float Most);

/// <summary>
/// What her joints allow. Whatever a scene, the mouse or a push asks for goes through here before anything is drawn: up to four fifths of the way a
/// joint follows freely, then it grows stiff, and it never passes its end. So no movement, however it was added up, pulls her apart.
/// </summary>
internal sealed class Skeleton(params Bone[] bones)
{
    private readonly Dictionary<string, Bone> _bones = bones.ToDictionary(b => b.Name);

    public IReadOnlyCollection<Bone> Bones => _bones.Values;
    public Bone this[string name] => _bones[name];

    /// <summary>Soft at the end of the way, like a joint, not like a wall.</summary>
    internal static float Hold(float v, float least, float most)
    {
        var end = v < 0 ? -least : most;
        if (end <= 0) return 0;
        float part = MathF.Abs(v) / end, free = 0.8f;
        if (part > free) part = free + (1 - free) * MathF.Tanh((part - free) / (1 - free));
        return MathF.CopySign(part * end, v);
    }

    private float Hold(string bone, float v) => Hold(v, _bones[bone].Least, _bones[bone].Most);

    public Pose Hold(Pose o)
    {
        var lean = Hold("hips", o.Lean);
        // the neck bends between chest and head: what counts is how far the head is tipped against the shoulders, not against the floor
        var tilt = lean + Hold("neck", o.Tilt - lean);
        return o with
        {
            Lean = lean, Tilt = tilt, Body = new(Hold("chest", o.Body.X), o.Body.Y),
            Look = new(Hold("head", o.Look.X), Hold("nod", o.Look.Y)), Gaze = o.Gaze is { } g ? new(Hold("eyes", g.X), Hold("eyes", g.Y)) : null,
            Arm = Hold("elbow_l", o.Arm), Hand = Hold("wrist_l", o.Hand), Raise = Math.Clamp(o.Raise, 0, _bones["shoulder_l"].Most),
            Lag = new(Hold("hair", o.Lag.X), Hold("hair", o.Lag.Y)),
        };
    }
}
