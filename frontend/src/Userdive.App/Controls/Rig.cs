using Avalonia;
using SkiaSharp;

namespace Userdive.App.Controls;

/// <summary>
/// The joints of an outfit that was taken apart into layers (Assets/Portrait/…/parts), and how each layer moves. Everything is in pixels of
/// the whole picture. A layer hangs on the one that carries it, as an arm on a shoulder: the body leans, the head turns on the neck, the
/// forearm waves at the elbow, the hand a little later at the wrist, and hair and cloth follow last.
/// </summary>
internal sealed class Rig
{
    /// <summary>From the back to the front, with the place of each cut-out in the whole picture.</summary>
    public required (string Name, SKRectI Box)[] Layers { get; init; }
    public required SKPoint Hips, Neck, HeadMiddle, HeadSize, LeftShoulder, Elbow, Wrist, RightShoulder, RightWrist, Bow;

    /// <summary>How much deeper than in the picture the head sits, hair and all: drawn as it is the neck looks long.</summary>
    public float Sits { get; init; }

    public static readonly Dictionary<string, Rig> All = new()
    {
        ["tide"] = new Rig
        {
            Layers = [("hair", new(8, 68, 822, 958)), ("sleeve_r", new(444, 261, 716, 650)), ("sleeve_l", new(137, 258, 398, 625)), ("body", new(41, 194, 820, 1202)), ("face", new(340, 123, 486, 248)), ("front", new(291, 22, 515, 255)), ("arm", new(198, 192, 349, 429))],
            Hips = new(400, 600), Neck = new(418, 256), Sits = 11, HeadMiddle = new(408, 168), HeadSize = new(104, 104),
            LeftShoulder = new(318, 300), Elbow = new(230, 396), Wrist = new(292, 284), RightShoulder = new(494, 288), RightWrist = new(646, 528), Bow = new(389, 326),
        },
    };

    private static SKPoint Turn(SKPoint p, SKPoint about, float angle)
    {
        var (sin, cos) = MathF.SinCos(angle);
        float x = p.X - about.X, y = p.Y - about.Y;
        return new(about.X + x * cos - y * sin, about.Y + x * sin + y * cos);
    }

    /// <summary>0 before a, 1 after b, and soft in between; a may be larger than b.</summary>
    private static float Ease(float v, float a, float b)
    {
        var t = Math.Clamp((v - a) / (b - a), 0, 1);
        return t * t * (3 - 2 * t);
    }

    public SKPoint Move(string layer, SKPoint p, Pose o) => layer switch
    {
        "body" => Body(p, o), "arm" => Arm(p, o), "sleeve_l" => LeftSleeve(p, o), "sleeve_r" => RightSleeve(p, o), "hair" => Hair(p, o), "front" => Fringe(p, o), _ => Face(p, o),
    };

    private SKPoint Body(SKPoint p, Pose o)
    {
        var (t, life) = (o.Time, o.Life);
        var up = Ease(p.Y, 760, 330);
        // weight goes from one leg to the other: the hips a little to one side, the shoulders back over them
        var sway = MathF.Sin(t * 0.8f) * life;
        var q = Turn(p, Hips, (o.Body.X * 0.030f + sway * 0.007f) * up);
        q.X += sway * 2.2f * Ease(p.Y, 1120, 640);
        // breath: the chest rises and widens
        var breath = MathF.Sin(t * 1.7f) * life;
        float cx = p.X - 398, chest = Ease(MathF.Sqrt(cx * cx * 0.5f + (p.Y - 340) * (p.Y - 340)), 210, 30);
        q.Y -= breath * 2.4f * chest;
        q.X += cx * breath * 0.010f * chest;
        // chest and shoulders turn with the look, or the neck would twist alone: what is in front goes far, the outline little,
        // the shoulder she turns to sinks back and the other one comes forward
        var turned = o.Body.X * Ease(p.Y, 860, 400);
        q.X += turned * (5 + 12 * Ease(MathF.Abs(cx), 190, 10));
        q.Y -= turned * 4 * Math.Clamp(cx / 110, -1, 1) * Ease(p.Y, 640, 330);
        // the ends of the bow hang loose
        var ends = Ease(p.Y, Bow.Y + 8, 400) * Ease(MathF.Abs(p.X - Bow.X), 84, 34) * Ease(p.Y, 476, 408);
        q.X += (MathF.Sin(t * 1.9f - p.Y * 0.03f) * 2.2f * life + o.Lag.X * 6) * ends;
        // the skirt: folds run down it, wide at the hem, and it swings on when she stops
        var hem = Ease(p.Y, 520, 1100) * (1 - 0.92f * Ease(MathF.Abs(p.X - 420), 170, 40) * Ease(p.Y, 980, 1090));
        q.X += ((MathF.Sin(t * 1.25f + p.X * 0.011f - p.Y * 0.007f) * 6 + MathF.Sin(t * 2.0f + p.X * 0.027f - p.Y * 0.012f) * 2.6f) * life - o.Body.X * 5 + o.Lag.X * 22) * hem;
        q.Y += (MathF.Sin(t * 1.5f + p.X * 0.022f) * 4.4f * life + MathF.Abs(o.Lag.X) * -4) * hem;
        return q;
    }

    private SKPoint On(SKPoint joint, Pose o) => Body(joint, o) - joint;

    /// <summary>The head as a stiff thing: it nods and tilts on the neck, and the neck is carried by the body.</summary>
    private SKPoint Skull(SKPoint p, Pose o)
    {
        var q = Turn(p, Neck, o.Tilt + o.Look.X * 0.042f + MathF.Sin(o.Time * 0.9f + 0.7f) * 0.014f * o.Life);
        return q + On(Neck, o) + new SKPoint(o.Look.X * 1.5f, Sits + Rises(o) * 2.5f);
    }

    /// <summary>How far the head as a whole goes aside when she turns; whatever grows on it goes along.</summary>
    private static SKPoint Aside(Pose o) => new(o.Look.X * 4, Rises(o) * 3);

    /// <summary>Looking up is done with the face; the head itself hardly leaves the shoulders, or the neck would grow.</summary>
    private static float Rises(Pose o) => o.Look.Y < 0 ? o.Look.Y * 0.3f : o.Look.Y;

    // The head is a ball: its outline hardly moves, and what is on its front slides over it, so that the far side grows narrow.
    private float Front(SKPoint p, float from, float to)
    {
        float u = (p.X - HeadMiddle.X) / HeadSize.X, v = (p.Y - HeadMiddle.Y) / HeadSize.Y;
        return Ease(u * u + v * v, from, to);
    }

    private SKPoint Face(SKPoint p, Pose o)
    {
        var front = Front(p, 1.06f, 0.27f);                                                 // flat as far as eyes and mouth reach: both eyes stay alike
        return Skull(p + Aside(o) + new SKPoint(o.Look.X * 11 * front, o.Look.Y * 8 * front), o);
    }

    /// <summary>The fringe and the shell lie in front of the face and go a little further than it.</summary>
    private SKPoint Fringe(SKPoint p, Pose o)
    {
        var front = Front(p, 1.5f, 0.1f);
        var q = p + Aside(o) + new SKPoint(o.Look.X * 13 * front, o.Look.Y * 9 * front);
        // the ends of the strands swing, the crown does not
        var ends = Ease(p.Y, 120, 250) * Ease(p.X, 380, 320);
        q.X += (MathF.Sin(o.Time * 1.6f + p.Y * 0.02f) * 1.8f * o.Life + o.Lag.X * 7) * ends;
        // the lock on her crown springs
        var lock_ = Ease(p.Y, 72, 30);
        q.X += (MathF.Sin(o.Time * 2.3f) * 3 * o.Life + o.Lag.X * 20) * lock_;
        q.Y += o.Lag.Y * 7 * lock_;
        return Skull(q, o);
    }

    private SKPoint Hair(SKPoint p, Pose o)
    {
        var (t, life) = (o.Time, o.Life);
        // at the root it is carried by the head, further down it is only pulled along
        var free = Ease(p.Y, 150, 700);
        var root = Skull(p + Aside(o), o) - p;
        var body = On(new SKPoint(400, Math.Clamp(p.Y, 300, 800)), o);
        var side = 2.1f * Ease(p.X, 300, 520);                                             // left and right do not swing in step
        var q = p + new SKPoint(root.X * (1 - free) + body.X * free, root.Y * (1 - free) + body.Y * free);
        var far = Ease(p.Y, 170, 420) * (0.3f + 0.7f * free);                               // where it grows on the head it does not swing at all
        q.X += ((MathF.Sin(t * 1.3f - p.Y * 0.012f + side) * 8 + MathF.Sin(t * 2.2f - p.Y * 0.029f + p.X * 0.011f + side) * 3.4f) * life + o.Lag.X * 34) * far;
        q.Y += (MathF.Cos(t * 1.15f + p.X * 0.012f + side) * 5 * life + o.Lag.Y * 14) * far;
        return q;
    }

    private SKPoint LeftSleeve(SKPoint p, Pose o)
    {
        var q = Turn(p, LeftShoulder, o.Arm * 0.30f + MathF.Sin(o.Time * 1.05f) * 0.014f * o.Life + o.Lag.X * 0.03f);
        // the wide end hangs from the elbow and swings after it
        var end = Ease(p.Y, 380, 540);
        q.X += (MathF.Sin(o.Time * 1.8f + p.Y * 0.025f) * 4 * o.Life + o.Lag.X * 13 - o.Hand * 26) * end;
        q.Y += MathF.Sin(o.Time * 1.5f + p.X * 0.04f) * 2.4f * o.Life * end;
        return q + On(LeftShoulder, o);
    }

    private SKPoint Arm(SKPoint p, Pose o)
    {
        // forearm at the elbow, then the hand at the wrist
        float ax = Wrist.X - Elbow.X, ay = Wrist.Y - Elbow.Y, along = ((p.X - Elbow.X) * ax + (p.Y - Elbow.Y) * ay) / (ax * ax + ay * ay);
        var q = Turn(p, Wrist, o.Hand * Ease(along, 0.86f, 1.12f));
        var idle = MathF.Sin(o.Time * 1.05f + 0.5f) * 0.020f * o.Life;
        q = Turn(q, Elbow, o.Arm + idle);
        return q + LeftSleeve(Elbow, o) - Elbow;
    }

    private SKPoint RightSleeve(SKPoint p, Pose o)
    {
        var (t, life) = (o.Time, o.Life);
        var hand = Ease(MathF.Sqrt((p.X - RightWrist.X - 30) * (p.X - RightWrist.X - 30) + (p.Y - RightWrist.Y - 14) * (p.Y - RightWrist.Y - 14)), 96, 36);
        var q = Turn(p, RightWrist, (MathF.Sin(t * 1.4f + 1) * 0.05f * life + o.Lag.X * 0.05f) * hand);
        q = Turn(q, RightShoulder, MathF.Sin(t * 0.95f + 1.3f) * 0.020f * life + o.Lag.X * 0.045f - o.Body.X * 0.012f);
        var end = Ease(p.Y, 430, 600) * (1 - hand);
        q.X += (MathF.Sin(t * 1.7f + p.Y * 0.025f + 2) * 3.4f * life + o.Lag.X * 11) * end;
        q.Y += MathF.Sin(t * 1.4f + p.X * 0.035f) * 2.4f * life * end;
        return q + On(RightShoulder, o);
    }
}
