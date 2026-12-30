using Avalonia;
using SkiaSharp;

namespace Userdive.App.Controls;

/// <summary>One beat of a small scene: for how long, and where head, eyes and body go. Tilt and Lean in radians; Wink: -1 the left eye of the picture, 1 the right one. Hop and Wave begin with the beat. Shut: how far the lids sink.</summary>
internal readonly record struct Beat(double Lasts, Vector Head, double Tilt, double Body, double Lean, string Face = "", int Wink = 0, Vector? Eyes = null, bool Hop = false, bool Wave = false, double Shut = 0, bool Laugh = false);

/// <summary>
/// How a movement travels through her: the eyes jump, the head follows in a small arc, the body comes after the head, hair and cloth last.
/// Apart from the screen, so that a film and the living figure move alike.
/// </summary>
internal sealed class Motion
{
    private Vector _eyes, _aim, _head, _speed, _hair, _hairSpeed;
    private double _body, _bodySpeed, _tilt, _tiltSpeed, _lean, _leanSpeed, _wink, _shut, _laugh, _dip, _dipSpeed, _hopFor = 9, _waveFor = 9;
    private Beat _beat;

    public bool IsQuiet => (_speed + _hairSpeed).Length + Math.Abs(_tiltSpeed) * 4 + Math.Abs(_bodySpeed) < 0.5;
    public void Push(Vector hair) => _hairSpeed += hair;

    /// <summary>She looks at something, mostly the mouse: the eyes go there, the head tips towards it, the body goes along a little.</summary>
    public void Look(double seconds, Vector at) => Step(seconds, new Beat(0, new(at.X * Figure.Turns, at.Y * Figure.Nods), at.X * Figure.Tips, at.X * Figure.Leans, at.X * Figure.Sways, Eyes: at));

    public void Step(double seconds, Beat to)
    {
        if (to != _beat)
        {
            _beat = to;
            if (to.Hop) (_hopFor, _hairSpeed) = (0, _hairSpeed + new Vector(0, 7));
            if (to.Wave) _waveFor = 0;
        }
        (_hopFor, _waveFor) = (_hopFor + seconds, _waveFor + seconds);
        var eyes = to.Eyes ?? to.Head;
        for (var left = seconds; left > 0; left -= 0.008)
        {
            var d = Math.Min(left, 0.008);
            _eyes += (eyes - _eyes) * Math.Min(1, d * 30);                                     // there in a tenth of a second
            _aim += (to.Head - _aim) * Math.Min(1, d * 12);                                    // the head sets off softly, not with a jerk
            _speed += ((_aim - _head) * 60 - _speed * 11.6) * d;
            _head += _speed * d;
            Spring(ref _tilt, ref _tiltSpeed, to.Tilt, 46, 9.4, d);
            Spring(ref _body, ref _bodySpeed, to.Body, 34, 8.4, d);
            Spring(ref _lean, ref _leanSpeed, to.Lean, 26, 7.6, d);
            _hairSpeed += (-_speed * 13 - new Vector(_tiltSpeed * 30 + _bodySpeed * 7 + _leanSpeed * 60, 0) - _hair * 34 - _hairSpeed * 3.6) * d;
            _hair += _hairSpeed * d;
            _wink += (to.Wink - _wink) * Math.Min(1, d * 26);
            _shut += (to.Shut - _shut) * Math.Min(1, d * 12);
            _laugh += ((to.Laugh ? 1 : 0) - _laugh) * Math.Min(1, d * 16);
            // while the head travels it sinks a little and comes up again: nobody turns along a ruler
            Spring(ref _dip, ref _dipSpeed, Math.Min(1, Math.Abs(_speed.X) / 4 + Math.Abs(_tiltSpeed) / 2), 120, 17, d);
        }
    }

    private static void Spring(ref double at, ref double speed, double to, double pull, double brake, double d)
    {
        speed += ((to - at) * pull - speed * brake) * d;
        at += speed * d;
    }

    /// <summary>Small scenes for when nobody needs her. Head: aside only a little, like when she follows the mouse (her owner does not want her to turn it far); down is more than 0. The eyes go all the way, -1 to 1.</summary>
    internal static readonly (string Name, Beat[] Beats)[] Scenes =
    [
        ("laugh", [new(1.2, new(0.26, 0.1), 0.24, 0.55, 0.030, Laugh: true, Eyes: new Vector(0.75, 0.1)), new(1.1, new(-0.24, 0.0), -0.22, -0.6, -0.030, "speaking", Eyes: new Vector(-0.7, 0.0)), new(1.0, new(0.12, 0.15), 0.15, 0.3, 0.012, "speaking", Eyes: new Vector(0.35, 0.15))]),
        ("look at the dress", [new(1.5, new(-0.28, 0.55), -0.08, -1.0, -0.028, Eyes: new Vector(-0.8, 0.55)), new(1.6, new(0.28, 0.5), 0.10, 1.0, 0.030, Eyes: new Vector(0.8, 0.5)), new(0.8, new(0.03, 0.0), -0.12, 0.1, -0.010, "speaking", Eyes: new Vector(0.1, 0.0))]),
        ("wink", [new(0.7, new(-0.17, -0.1), -0.12, -0.4, -0.018, Eyes: new Vector(-0.5, -0.1)), new(1.4, new(0.21, 0.05), 0.23, 0.6, 0.030, Wink: 1, Laugh: true, Eyes: new Vector(0.6, 0.05)), new(0.5, new(0.10, 0.0), 0.10, 0.3, 0.010, Eyes: new Vector(0.3, 0.0))]),
        ("think", [new(1.2, new(0.24, -0.7), 0.12, 0.35, 0.015, "thinking", Eyes: new Vector(0.7, -0.7)), new(0.8, new(-0.21, -0.4), -0.14, -0.35, -0.018, "thinking", Eyes: new Vector(-0.6, -0.4)), new(1.0, new(0, 0.2), 0.16, 0.2, 0.012, "acting", Eyes: new Vector(0.0, 0.2))]),
        ("nod", [new(0.24, new(0.03, 0.9), 0.02, 0.1, 0.004, Eyes: new Vector(0.1, 0.9)), new(0.24, new(0.03, -0.35), 0.02, 0.1, 0, Eyes: new Vector(0.1, -0.35)), new(0.24, new(0.03, 0.8), 0.03, 0.1, 0.004, Eyes: new Vector(0.1, 0.8)), new(0.24, new(0.03, -0.2), 0.03, 0.1, 0, Eyes: new Vector(0.1, -0.2)), new(0.8, new(0.07, 0.1), 0.12, 0.2, 0.010, "speaking", Eyes: new Vector(0.2, 0.1))]),
        ("shake the head", [new(0.30, new(-0.28, 0.1), -0.05, -0.25, 0, Eyes: default(Vector)), new(0.30, new(0.28, 0.1), 0.05, 0.25, 0, Eyes: default(Vector)), new(0.30, new(-0.24, 0.1), -0.04, -0.2, 0, Eyes: default(Vector)), new(0.30, new(0.17, 0.1), 0.03, 0.15, 0, Eyes: default(Vector)), new(0.7, new(0, 0), -0.10, 0, -0.006, Eyes: new Vector(0, 0))]),
        ("shy", [new(0.8, new(-0.26, 0.75), -0.17, -0.7, -0.024, Eyes: new Vector(-0.9, 0.8), Shut: 0.35), new(0.9, new(-0.19, 0.6), -0.20, -0.6, -0.026, Eyes: new Vector(0.8, 0.0), Shut: 0.15), new(0.8, new(-0.26, 0.8), -0.18, -0.7, -0.024, Eyes: new Vector(-0.8, 0.9), Shut: 0.4), new(0.8, new(0.03, 0.1), 0.10, 0.1, 0.006, "speaking", Eyes: new Vector(0.1, 0.1))]),
        ("surprise", [new(0.7, new(0.03, -0.5), -0.04, 0.0, -0.022, "ask", Hop: true, Eyes: new Vector(0.1, -0.5)), new(0.8, new(0.16, 0.1), 0.17, 0.35, 0.022, "ask", Eyes: new Vector(0.45, 0.1)), new(0.8, new(-0.03, 0.05), -0.12, -0.1, -0.012, "speaking", Eyes: new Vector(-0.1, 0.05))]),
        ("stretch", [new(1.1, new(-0.07, -0.9), -0.13, -0.35, -0.045, Shut: 1, Eyes: new Vector(-0.2, -0.9)), new(1.0, new(0.10, -0.7), 0.16, 0.4, 0.045, Shut: 1, Eyes: new Vector(0.3, -0.7)), new(0.35, new(0.03, 0.6), 0.02, 0.1, 0.010, Shut: 0.5, Eyes: new Vector(0.1, 0.6)), new(0.7, new(0.03, 0.0), 0.08, 0.1, 0.004, Eyes: new Vector(0.1, 0.0))]),
        ("jump for joy", [new(0.75, new(0.14, -0.1), 0.18, 0.35, 0.020, "speaking", Hop: true, Eyes: new Vector(0.4, -0.1)), new(0.76, new(-0.14, -0.1), -0.18, -0.35, -0.020, "speaking", Hop: true, Eyes: new Vector(-0.4, -0.1)), new(0.9, new(0.07, 0.1), 0.12, 0.2, 0.010, "speaking", Eyes: new Vector(0.2, 0.1))]),
        ("greet", [new(2.0, new(-0.12, 0.0), -0.16, -0.35, -0.018, Wave: true, Eyes: new Vector(-0.35, 0.0)), new(1.0, new(0.07, 0.1), 0.12, 0.2, 0.010, Laugh: true, Eyes: new Vector(0.2, 0.1))]),
    ];

    /// <summary>Up in the air and down again. t: seconds since she bent her knees.</summary>
    internal static double Hopping(double t) => t is < 0 or >= 0.75 ? 0
        : t < 0.1 ? -0.025 * Math.Sin(t / 0.1 * Math.PI) : t < 0.45 ? 0.028 * Math.Sin((t - 0.1) / 0.35 * Math.PI) : -0.018 * Math.Sin((t - 0.45) / 0.3 * Math.PI) * (1 - (t - 0.45) / 0.3);

    /// <summary>Slow and never twice the same, -1 to 1: sines whose periods do not fit into each other.</summary>
    internal static float Drift(double t, double seed) =>
        (float)(0.5 * Math.Sin(t * 0.53 + seed) + 0.32 * Math.Sin(t * 1.17 + seed * 2.1) + 0.18 * Math.Sin(t * 2.03 + seed * 3.7));

    /// <summary>
    /// A greeting: she takes a little swing back, the upper arm lifts, three waves that grow smaller, and the arm sinks again.
    /// The hand is always a moment behind the forearm. t: seconds since it began.
    /// </summary>
    internal static (double Arm, double Hand, double Raise) Waving(double t)
    {
        if (t is < 0 or > WaveTime) return (0, 0, 0);
        static double Rise(double v, double a, double b) { var k = Math.Clamp((v - a) / (b - a), 0, 1); return k * k * (3 - 2 * k); }
        double Swing(double at)
        {
            var k = at - 0.30;
            if (k < 0) return 0;
            var beat = Math.Sin(k * 10.5);
            return Math.Sign(beat) * Math.Pow(Math.Abs(beat), 0.8) * Math.Exp(-k * 0.55) * (1 - Rise(at, 1.6, 2.2));      // quick through the middle, a rest at the ends
        }
        var back = -0.07 * Math.Sin(Math.Clamp(t / 0.3, 0, 1) * Math.PI);
        return (back + 0.23 * Swing(t), 0.30 * Swing(t - 0.085), Rise(t, 0.12, 0.42) * (1 - Rise(t, 1.75, WaveTime)));
    }

    internal const double WaveTime = 2.5;

    public Pose Pose(double now, float life, double tilt, double hop, double blink, double talk, double sinceWave)
    {
        var wave = Waving(_waveFor < WaveTime ? _waveFor : sinceWave);
        if (_hopFor < 0.75) hop = Hopping(_hopFor);
        var look = _head + new Vector(Drift(now, 1.3) * 0.10, Drift(now, 4.1) * 0.08) * life;
        var lean = -_speed.X * 0.004 + Drift(now, 2.6) * 0.016 * life - wave.Raise * 0.035;     // she leans into the turn, and to the hand she waves with
        return new Pose((float)now, life, new((float)look.X, (float)(look.Y + _dip * 0.16)),
            new((float)Math.Clamp(_hair.X, -1.4, 1.4), (float)Math.Clamp(_hair.Y, -1.2, 1.2)), (float)(_tilt + tilt * 0.6 + lean), (float)hop, (float)Math.Max(blink, _shut), (float)Math.Min(1, talk))
        {
            Gaze = new((float)Math.Clamp(_eyes.X, -1, 1), (float)Math.Clamp(_eyes.Y, -1, 1)), Body = new((float)_body, 0), Lean = (float)_lean, Wink = (float)_wink, Laugh = (float)_laugh,
            Arm = (float)wave.Arm, Hand = (float)wave.Hand, Raise = (float)wave.Raise,
        };
    }
}
