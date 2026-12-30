using System.Globalization;
using Avalonia;
using Avalonia.Platform;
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
    public (string Name, SKRectI Box)[] Layers { get; private init; } = [];
    public required SKPoint Hips, Neck, HeadMiddle, LeftShoulder, Elbow, Wrist, RightShoulder, RightWrist, Bow;

    /// <summary>Where the skull sits on the neck.</summary>
    public required SKPoint Nape { get; init; }

    /// <summary>How much deeper than in the picture the head sits, hair and all: drawn as it is the neck looks long.</summary>
    public float Sits { get; init; }

    /// <summary>One cut-out. Kind: which joint carries it. Root and Length: where a lock of hair grows and how long it is. Near: how much further than
    /// its neighbours it goes when she turns. Loose: how freely it swings. Phase: so that no two of them swing in step.</summary>
    internal sealed record Part(string Name, string Kind, SKRectI Box, SKPoint Root, float Length, float Near, float Loose, float Phase);

    private readonly Dictionary<string, Part> _parts = [];

    /// <summary>The list beside the pictures, made by packaging/layers/export.py, from the back to the front.</summary>
    public required Part[] Parts
    {
        init
        {
            foreach (var part in value) _parts[part.Name] = part;
            Layers = [.. value.Select(p => (p.Name, p.Box))];
        }
    }

    /// <summary>The drawn lids: a sheet for each eye with thirty pictures from open to shut, six in a row, twice as fine as the picture of her.
    /// How far the lid is down in each of them, and the place of one picture beside each eye.</summary>
    public required float[] Shut { get; init; }
    public static readonly SKRect LidPlace = new(-32, -30, 32, 24);

    /// <summary>Which two pictures of the blink lie next to this moment, and how far it is from the first to the second.</summary>
    internal (int First, int Second, float Part) Lid(float shut)
    {
        var second = Array.FindIndex(Shut, s => s >= shut);
        if (second <= 0) return second < 0 ? (Shut.Length - 1, Shut.Length - 1, 0) : (0, 0, 0);
        var gap = Shut[second] - Shut[second - 1];
        return (second - 1, second, gap < 1e-4f ? 1 : (shut - Shut[second - 1]) / gap);
    }

    public string KindOf(string layer) => _parts.TryGetValue(layer, out var part) ? part.Kind : layer;

    private static Part[] Read(string outfit)
    {
        using var text = new StreamReader(AssetLoader.Open(new Uri($"avares://Userdive.App/Assets/Portrait/{outfit}/parts/parts.txt")));
        var parts = new List<Part>();
        while (text.ReadLine() is { } line)
        {
            if (line.Length == 0 || line[0] == '#') continue;
            var w = line.Split(' ');
            float N(int i) => float.Parse(w[i], CultureInfo.InvariantCulture);
            parts.Add(new Part(w[0], w[1], new((int)N(2), (int)N(3), (int)N(4), (int)N(5)), new(N(6), N(7)), N(8), N(9), N(10), parts.Count * 2.4f));
        }
        return [.. parts];
    }

    /// <summary>What her joints allow.</summary>
    public required Skeleton Bones { get; init; }

    /// <summary>The middle of each eye in the resting face, and how much larger it is drawn than in the picture, so that both are equally wide.</summary>
    public required (SKPoint At, float Size) LeftEye { get; init; }
    public required (SKPoint At, float Size) RightEye { get; init; }

    public static readonly Dictionary<string, Rig> All = new()
    {
        ["tide"] = new Rig
        {
            Parts = Read("tide"),
            Shut = [0, 0.003735f, 0.01274f, 0.03198f, 0.04859f, 0.08427f, 0.104f, 0.1562f, 0.1754f, 0.2435f, 0.2593f, 0.3417f, 0.352f, 0.4465f, 0.4501f, 0.5499f, 0.5535f, 0.648f, 0.6583f, 0.7407f, 0.7565f, 0.8246f, 0.8438f, 0.896f, 0.9157f, 0.9514f, 0.968f, 0.9873f, 0.9963f, 1],
            LeftEye = (new(377.9f, 188.4f), 1), RightEye = (new(433.2f, 175.7f), 1),
            Bones = new(
                new("hips", "", new(400, 600), -0.06f, 0.06f), new("chest", "hips", new(398, 330), -1, 1),
                new("neck", "chest", new(415, 236), -0.16f, 0.24f), new("head", "neck", new(408, 168), -1, 1), new("nod", "neck", new(408, 168), -1, 1), new("eyes", "head", new(405, 182), -1, 1),
                new("shoulder_l", "chest", new(318, 300), 0, 1), new("elbow_l", "shoulder_l", new(230, 396), -0.26f, 0.26f), new("wrist_l", "elbow_l", new(292, 284), -0.32f, 0.32f),
                new("shoulder_r", "chest", new(494, 288), -0.12f, 0.12f), new("wrist_r", "shoulder_r", new(646, 528), -0.12f, 0.12f),
                new("hair", "head", new(408, 110), -1.4f, 1.4f)),
            Hips = new(400, 600), Neck = new(418, 256), Nape = new(415, 236), Sits = 11, HeadMiddle = new(400.6f, 160.6f),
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

    public SKPoint Move(string layer, SKPoint p, Pose o)
    {
        var part = _parts.GetValueOrDefault(layer);
        var (near, loose) = part is null ? (0f, 1f) : (part.Near, part.Loose);
        return (part?.Kind ?? layer) switch
        {
            "body" => Body(p, o, near, loose), "neck" => Throat(p, o), "arm" => Arm(p, o), "sleeve_l" => LeftSleeve(p, o, loose), "sleeve_r" => RightSleeve(p, o, loose),
            "hair" => Hair(p, o), "lock" => Lock(p, o, part!), "front" => Fringe(p, o, near, loose), "iris" => Iris(p, o, near, loose), "eye" => Eye(p, o, near), _ => Face(p, o, near),
        };
    }

    private SKPoint Body(SKPoint p, Pose o, float near = 0, float loose = 1)
    {
        var (t, life) = (o.Time, o.Life);
        var up = Ease(p.Y, 760, 330);
        // weight goes from one leg to the other: the hips a little to one side, the shoulders back over them
        var sway = Motion.Drift(t * 0.9, 5.2) * 1.8f * life;
        var q = Turn(p, Hips, (o.Body.X * 0.016f + o.Lean + sway * 0.007f) * up);
        q.X += sway * 2.2f * Ease(p.Y, 1120, 640);
        // breath: the chest rises and widens
        var breath = MathF.Sin(t * 1.7f) * life;
        float cx = p.X - 398, chest = Ease(MathF.Sqrt(cx * cx * 0.5f + (p.Y - 340) * (p.Y - 340)), 210, 30);
        q.Y -= breath * 2.4f * chest;
        q.X += cx * breath * 0.010f * chest;
        // Chest and shoulders are a barrel that turns under the neck: its front goes far, its sides hardly at all, the far shoulder grows narrow and the
        // near one wide, and what is pinned to the front goes furthest. At the neck nothing moves, or the head would slide along.
        var turned = o.Body.X * Ease(p.Y, 860, 420) * Ease(p.Y, 258, 330);
        float round = cx / 105, side = Math.Clamp(round, -1.3f, 1.3f);
        q.X += turned * (40 * (1 / (1 + 1.3f * round * round) - 0.35f) + 34 * near) - cx * (0.05f * MathF.Abs(turned) + 0.07f * turned * side) * Ease(MathF.Abs(cx), 420, 160);
        q.Y -= turned * 6 * Math.Clamp(cx / 110, -1, 1) * Ease(p.Y, 640, 330);
        // the ends of the bow hang loose
        var ends = Ease(p.Y, Bow.Y + 8, 400) * Ease(MathF.Abs(p.X - Bow.X), 84, 34) * Ease(p.Y, 476, 408);
        q.X += (MathF.Sin(t * 1.9f - p.Y * 0.03f) * 2.2f * life + o.Lag.X * 6) * ends * (near > 0 ? loose : 0.3f);        // the ribbon, not the blouse under it

        // the skirt: folds run down it, wide at the hem, and it swings on when she stops
        // every layer of it a little later than the one above, and the lower the wider
        t -= loose * 0.55f;
        var hem = loose * Ease(p.Y, 520, 1100) * (1 - 0.92f * Ease(MathF.Abs(p.X - 420), 170, 40) * Ease(p.Y, 980, 1090));
        q.X += ((MathF.Sin(t * 1.25f + p.X * 0.011f - p.Y * 0.007f) * 6 + MathF.Sin(t * 2.0f + p.X * 0.027f - p.Y * 0.012f) * 2.6f) * life - o.Body.X * 5 + o.Lag.X * 22) * hem;
        q.Y += (MathF.Sin(t * 1.5f + p.X * 0.022f) * 4.4f * life + MathF.Abs(o.Lag.X) * -4) * hem;
        return q;
    }

    /// <summary>The neck bends: below it belongs to the shoulders, above to the head.</summary>
    private SKPoint Throat(SKPoint p, Pose o)
    {
        var (low, high, k) = (Body(p, o), Skull(p, o), Ease(p.Y, 262, 206));
        return new(low.X + (high.X - low.X) * k, low.Y + (high.Y - low.Y) * k);
    }

    private SKPoint On(SKPoint joint, Pose o) => Body(joint, o) - joint;

    /// <summary>The head as a stiff thing: it nods and tilts on the neck, and the neck is carried by the body.</summary>
    private SKPoint Skull(SKPoint p, Pose o)
    {
        // she tips it where the skull sits on the neck, just under the ears, not down at the collar: so it stays above her shoulders
        var q = Turn(p, Nape, Tipped(o));
        return q + On(Neck, o) + new SKPoint(0, Sits + Rises(o) * 2.5f);
    }

    private static float Tipped(Pose o) => o.Tilt + Motion.Drift(o.Time, 0.7) * 0.010f * o.Life;

    /// <summary>Looking up is done with the face; the head itself hardly leaves the shoulders, or the neck would grow.</summary>
    private static float Rises(Pose o) => o.Look.Y < 0 ? o.Look.Y * 0.3f : o.Look.Y;

    // ---- the head as a solid thing
    // Every point of it has a depth: the nose lies furthest in front, then fringe, eyes and cheeks, the ears in the middle and the hair behind them. It turns
    // about its own axis, which leans a little in the picture. So the far cheek really grows narrow, the near one wide, and what is behind goes the other way.
    private const float Yaw = 0.38f, Pitch = 0.20f, Leans = -0.226f;                         // how far she turns at most, and how her head leans in the picture, in radians
    private const float Axis = 12;                                                          // how deep in the head the axis lies

    private static float Round(float u) => MathF.Cos(Math.Clamp(u, -1, 1) * MathF.PI / 2 * 0.92f);
    private SKPoint Local(SKPoint p) => Turn(p, HeadMiddle, -Leans) - HeadMiddle;
    private float Skin(SKPoint p) { var l = Local(p); return 56 * Round(l.X / 66) * Round((l.Y - 35) / 125); }

    /// <summary>Where a point goes that lies z pixels in front of the middle of her head.</summary>
    private SKPoint Spin(SKPoint p, float z, Pose o)
    {
        if (o.Look == default) return p;
        var l = Local(p);
        var (sin, cos) = MathF.SinCos(o.Look.X * Yaw);
        var (down, flat) = MathF.SinCos(Rises(o) * Pitch);
        z -= Axis;
        float deep = z * cos - l.X * sin, near = 1 + (deep - z) * 0.0011f;                    // what comes nearer looks a little larger
        var q = new SKPoint((l.X * cos + z * sin) * near, (l.Y * flat + z * down) * near);
        return Turn(HeadMiddle + q, HeadMiddle, Leans);
    }

    /// <summary>
    /// Hair is a cap over the skull, and a ball looks equally wide from every side: its outline stays where it is, and what lies on it slides over
    /// from one edge to the other. (Turned like a plate it would grow narrow and show a second head behind the first.)
    /// </summary>
    private SKPoint Slide(SKPoint p, float extra, Pose o)
    {
        if (o.Look == default) return p;
        var l = Local(p);
        float u = l.X / 108, v = (l.Y + 5) / 140, over = Round(u) * Round(v) - Round(1);
        var q = new SKPoint(l.X + (78 * over + extra * Round(u)) * MathF.Sin(o.Look.X * Yaw), l.Y + (60 * over + extra) * MathF.Sin(Rises(o) * Pitch));
        return Turn(HeadMiddle + q, HeadMiddle, Leans);
    }

    /// <summary>How far a point of the face goes when the head turns. Each iris goes as a whole, so that both eyes stay equally big.</summary>
    internal SKPoint Turned(SKPoint p, Pose o, (Point Left, Point Right)? eyes, Point mouth)
    {
        SKPoint nose = new((float)mouth.X - 6, (float)mouth.Y - 15);
        var go = Spin(p, Skin(p) + 11 * Ease((p - nose).Length, 15, 2), o) - p;
        if (eyes is { } e)
            foreach (var eye in (ReadOnlySpan<Point>)[e.Left, e.Right])
            {
                var at = new SKPoint((float)eye.X, (float)eye.Y);
                var iris = Ease((p - at).Length, 40, 23);
                var whole = Spin(at, Skin(at), o) - at;
                go = new(go.X + (whole.X - go.X) * iris, go.Y + (whole.Y - go.Y) * iris);
            }
        return go;
    }

    /// <summary>Carried by the head, once it has turned.</summary>
    internal SKPoint Carried(SKPoint p, Pose o) => Skull(p, o);

    private SKPoint Face(SKPoint p, Pose o, float near = 0) => Carried(Spin(p, Skin(p) + near * 40, o), o);

    /// <summary>White, iris and lashes of one eye turn as one piece, so that neither eye ever becomes smaller than the other.</summary>
    private SKPoint Eye(SKPoint p, Pose o, float near, SKPoint? slid = null)
    {
        var (at, size) = p.X < 405 ? LeftEye : RightEye;
        if (slid is not null) size = 1;
        // Turned aside both eyes look a little narrower, both by the same measure. And the far one stops before it reaches the edge of her cheek.
        var narrow = size * (1 - 0.30f * (1 - MathF.Cos(o.Look.X * Yaw * 1.6f)));
        var off = Turn(p, at, -Leans) - at + Turn(new SKPoint(at.X + (slid?.X ?? 0), at.Y + (slid?.Y ?? 0)), at, -Leans) - at;
        var l = Local(Spin(at, Skin(at) * 0.86f + near * 40, o));
        const float cheek = 57, half = 15;
        var room = cheek * MathF.Cos(o.Look.X * Yaw) - 3 - half * narrow;
        if (MathF.Abs(l.X) > room - 6) l.X = MathF.CopySign(room - 6 + 6 * MathF.Tanh((MathF.Abs(l.X) - room + 6) / 6), l.X);
        var q = HeadMiddle + l + new SKPoint(off.X * narrow, off.Y * size);
        return Carried(Turn(q, HeadMiddle, Leans), o);
    }

    /// <summary>An iris slides in the white as one piece; the light in it stays behind, because the lamp does not move with her eyes.</summary>
    private SKPoint Iris(SKPoint p, Pose o, float near, float loose)
    {
        var gaze = o.Gaze ?? o.Look;
        return Eye(p, o, near, new(gaze.X * 4.6f * (1 + loose), gaze.Y * 2.6f * (1 + loose)));
    }

    /// <summary>The fringe, the shell and the locks beside her cheek: they lie on a larger ball than the face.</summary>
    private SKPoint Fringe(SKPoint p, Pose o, float near = 0, float loose = 1)
    {
        var q = Slide(p, near * 40, o);
        // hair hangs: when she tips her head, the lock beside her cheek stays nearly upright and does not stand off like a cone
        SKPoint grows = new(372, 104);
        q = Turn(q, Slide(grows, 0, o), -Tipped(o) * 0.75f * Ease(p.Y, 110, 230) * Ease(p.X, 385, 335));
        // the ends of the strands swing, the crown does not
        var ends = Ease(p.Y, 120, 250) * Ease(p.X, 380, 320);
        q.X += (Motion.Drift(o.Time * 1.6 + p.Y * 0.012, 0.4) * 3 * o.Life + o.Lag.X * 5.5f) * ends * loose;
        // the lock on her crown springs
        var lock_ = Ease(p.Y, 72, 30);
        q.X += (Motion.Drift(o.Time * 2.2, 2.2) * 4.5f * o.Life + o.Lag.X * 22) * lock_;
        q.Y += o.Lag.Y * 8 * lock_;
        return Skull(q, o);
    }

    private SKPoint Hair(SKPoint p, Pose o)
    {
        var (t, life) = (o.Time, o.Life);
        // at the root it is carried by the head, further down it is only pulled along
        var free = Ease(p.Y, 140, 480);
        var root = Skull(p - new SKPoint(MathF.Sin(o.Look.X * Yaw) * 16 * Ease(p.Y, 150, 215) * Ease(p.Y, 400, 260), 0), o) - p;       // the crown stays under the cap; at the nape it goes the other way
        var body = On(new SKPoint(400, Math.Clamp(p.Y, 300, 800)), o);
        var side = 2.1f * Ease(p.X, 300, 520);                                             // left and right do not swing in step
        var q = p + new SKPoint(root.X * (1 - free) + body.X * free, root.Y * (1 - free) + body.Y * free);
        var far = Ease(p.Y, 170, 420) * (0.3f + 0.7f * free);                               // where it grows on the head it does not swing at all
        q.X += ((MathF.Sin(t * 1.3f - p.Y * 0.012f + side) * 8 + MathF.Sin(t * 2.2f - p.Y * 0.029f + p.X * 0.011f + side) * 3.4f) * life + o.Lag.X * 34) * far;
        q.Y += (MathF.Cos(t * 1.15f + p.X * 0.012f + side) * 5 * life + o.Lag.Y * 14) * far;
        return q;
    }

    /// <summary>One lock: it goes with all the hair, and swings about the place where it grows, the tip last and widest.</summary>
    private SKPoint Lock(SKPoint p, Pose o, Part lockOf)
    {
        var along = Math.Clamp((p - lockOf.Root).Length / lockOf.Length, 0, 1);
        var free = along * along * Math.Min(lockOf.Length, 120) * lockOf.Loose;
        var q = Hair(p, o);
        q.X += (Motion.Drift(o.Time * 1.9 - along * 0.9, lockOf.Phase) * 0.055f * o.Life + o.Lag.X * 0.040f) * free;
        q.Y += (Motion.Drift(o.Time * 1.6 - along * 0.9, lockOf.Phase + 1.7) * 0.030f * o.Life + o.Lag.Y * 0.030f) * free;
        return q;
    }

    private SKPoint LeftSleeve(SKPoint p, Pose o, float loose = 1)
    {
        var q = Turn(p, LeftShoulder, o.Arm * 0.30f + o.Raise * 0.11f + MathF.Sin(o.Time * 1.05f) * 0.014f * o.Life + o.Lag.X * 0.03f);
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

    private SKPoint RightSleeve(SKPoint p, Pose o, float loose = 1)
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
