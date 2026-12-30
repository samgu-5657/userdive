using System.Numerics;

namespace Userdive.App.Controls.Avatar;

/// <summary>
/// Brings one figure to life: from the same Pose and mood that move the flat picture it makes the turn of every bone, the shapes of the
/// face and the swing of whatever hangs. One of these for each figure on the screen, for each swings by itself. Knows nothing of how it is drawn.
/// </summary>
public sealed class AvatarMotion
{
    private readonly LoadedAvatarModel _model;
    private readonly int[] _order;                       // parents before their children
    private readonly Matrix4x4[] _moved;                 // what happens to everything that hangs on a node, in the space of the model
    private readonly Quaternion[] _turned;
    private readonly Dictionary<int, Quaternion> _turn = [];
    private readonly Dictionary<string, float> _face = new(StringComparer.OrdinalIgnoreCase);
    private readonly (Vector3 Now, Vector3 Before)[][] _tips;
    private readonly HashSet<int> _springs = [];
    private readonly Dictionary<int, (int Chain, int Joint)> _hangs = [];
    private readonly bool _isPerson;
    private float _time = float.NaN;
    private Vector2 _eyes;

    public AvatarMotion(LoadedAvatarModel model)
    {
        _model = model;
        var n = model.Nodes.Length;
        (_moved, _turned) = (new Matrix4x4[n], new Quaternion[n]);
        var depth = new int[n];
        for (var i = 0; i < n; i++) for (var p = model.Nodes[i].Parent; p >= 0; p = model.Nodes[p].Parent) depth[i]++;
        _order = [.. Enumerable.Range(0, n).OrderBy(i => depth[i])];
        _isPerson = model.Bones.ContainsKey("head");
        _tips = [.. model.Springs.Select(s => new (Vector3, Vector3)[s.Joints.Length])];
        for (var c = 0; c < model.Springs.Count; c++)
        for (var j = 0; j < model.Springs[c].Joints.Length; j++)
            if (_springs.Add(model.Springs[c].Joints[j].Node)) _hangs[model.Springs[c].Joints[j].Node] = (c, j);
    }

    public LoadedAvatarModel Model => _model;

    /// <summary>How much of every shape of a mesh shows, by the place of the shape.</summary>
    public Dictionary<int, float[]> Shapes { get; } = [];

    /// <summary>The joints of one piece, ready for the shader: three rows for each.</summary>
    public void Joints(LoadedPrimitive piece, Span<Vector4> rows)
    {
        for (var i = 0; i < piece.Palette.Length; i++)
        {
            var node = piece.Palette[i];
            var m = piece.Unbind[i] * _model.Nodes[node].World * _moved[node];
            rows[i * 3] = new(m.M11, m.M21, m.M31, m.M41);
            rows[i * 3 + 1] = new(m.M12, m.M22, m.M32, m.M42);
            rows[i * 3 + 2] = new(m.M13, m.M23, m.M33, m.M43);
        }
    }

    public Vector3 Place(string bone) => _model.Bones.TryGetValue(bone, out var n) ? Vector3.Transform(_model.Nodes[n].World.Translation, _moved[n]) : _model.Center;

    /// <summary>Moves her to a moment. The first moment, or one long after the last, is taken as rest: nothing swings into it.</summary>
    public void Go(Pose pose, string look)
    {
        var passed = pose.Time - _time;
        var fresh = float.IsNaN(_time) || passed is < 0 or > 1.5f;
        _time = pose.Time;
        var step = fresh ? 1 : 1 - MathF.Exp(-Math.Clamp(passed, 0, 0.1f) * 11);
        Mood(pose, look, step);
        _eyes = Vector2.Lerp(_eyes, new Vector2(pose.Look.X, pose.Look.Y), fresh ? 1 : 1 - MathF.Exp(-Math.Max(passed, 0) * 26));
        if (_isPerson) Body(pose, look);
        var hips = _model.BoneAt("hips") ?? _model.Center;
        var breath = MathF.Sin(pose.Time * 1.7f) * pose.Life;
        var root = Matrix4x4.CreateTranslation(MathF.Sin(pose.Time * 0.8f) * 0.004f * pose.Life, pose.Hop * 0.9f + breath * 0.0012f, 0);
        if (!_isPerson) root = Around(_model.Center, Matrix4x4.CreateFromYawPitchRoll(pose.Look.X * 0.4f, pose.Look.Y * 0.18f, -pose.Tilt)) * root;
        if (fresh)
        {
            Place(root, 0);
            for (var c = 0; c < _tips.Length; c++) for (var j = 0; j < _tips[c].Length; j++) { var at = Rest(_model.Springs[c].Joints[j]); _tips[c][j] = (at, at); }
            for (var i = 0; i < 90; i++) Place(root, 1 / 60f);
            return;
        }
        for (var left = Math.Min(passed, 0.1f); left > 1e-4f; left -= 1 / 60f) Place(root, Math.Min(left, 1 / 60f));
        if (passed <= 1e-4f) Place(root, 0);
    }

    // ---------------------------------------------------------------- the face
    private static readonly Dictionary<string, (string Shape, float Much)[]> Moods = new()
    {
        ["off"] = [("relaxed", 0.22f)],
        ["listening"] = [("happy", 0.16f), ("surprised", 0.14f)],
        ["thinking"] = [("relaxed", 0.12f), ("ou", 0.22f), ("surprised", 0.10f)],
        ["acting"] = [("relaxed", 0.55f), ("surprised", 0.12f)],
        ["paused"] = [("relaxed", 0.35f), ("blink", 0.42f)],
        ["ask"] = [("surprised", 0.22f), ("sad", 0.26f), ("oh", 0.10f)],
        ["halted"] = [("surprised", 0.78f), ("oh", 0.34f)],
        ["speaking"] = [("happy", 1f)],
        ["gone"] = [("relaxed", 0.30f), ("blink", 1f)],
    };

    private void Mood(Pose pose, string look, float step)
    {
        var wanted = Moods.GetValueOrDefault(look, Moods["off"]);
        foreach (var name in _face.Keys.Concat(wanted.Select(w => w.Shape)).Distinct().ToArray())
        {
            var to = wanted.FirstOrDefault(w => w.Shape == name).Much;
            _face[name] = _face.GetValueOrDefault(name) + (to - _face.GetValueOrDefault(name)) * step;
        }
        foreach (var (mesh, count) in _model.Primitives.Where(p => p.Morphs.Length > 0).Select(p => (p.Mesh, p.Morphs.Length)).Distinct())
        {
            if (!Shapes.TryGetValue(mesh, out var w) || w.Length < count) Shapes[mesh] = w = new float[count];
            Array.Clear(w);
        }
        foreach (var (name, much) in _face) Add(name, much);
        // a blink closes what the mood left open, and no more
        var shut = Math.Max(_face.GetValueOrDefault("blink"), _face.GetValueOrDefault("happy") * 0.0f);
        Add("blink", Math.Max(0, pose.Blink - shut) * (1 - 0.6f * _face.GetValueOrDefault("happy")));
        var room = 1 - 0.7f * _face.GetValueOrDefault("happy");          // a laughing mouth is open already
        Add("aa", pose.Talk * 0.62f * room);
        Add("ih", pose.Talk * 0.18f * room * (0.5f + 0.5f * MathF.Sin(pose.Time * 5.1f)));

        void Add(string expression, float much)
        {
            if (much <= 0 || !_model.Expressions.TryGetValue(expression, out var binds)) return;
            foreach (var (mesh, morph, weight) in binds)
                if (Shapes.TryGetValue(mesh, out var w) && morph >= 0 && morph < w.Length) w[morph] = Math.Min(1, w[morph] + weight * much);
        }
    }

    // ---------------------------------------------------------------- the bones
    private void Turn(string bone, float right, float up, float side)       // radians: looks to the right of the picture, looks up, tilts to the right of the picture
    {
        if (_model.Bones.TryGetValue(bone, out var n))
            _turn[n] = Quaternion.CreateFromAxisAngle(Vector3.UnitZ, -side) * Quaternion.CreateFromAxisAngle(Vector3.UnitX, -up) * Quaternion.CreateFromAxisAngle(Vector3.UnitY, right);
    }

    private void Body(Pose pose, string look)
    {
        _turn.Clear();
        var (t, life) = (pose.Time, pose.Life);
        float x = pose.Look.X, y = -pose.Look.Y, sway = MathF.Sin(t * 0.8f) * life, breath = MathF.Sin(t * 1.7f) * life;
        var lagging = pose.Lag.X * 0.05f;                                     // the body comes after the head
        Turn("hips", x * 0.05f, 0, sway * 0.010f);
        Turn("spine", x * 0.09f - lagging, -0.02f, -sway * 0.012f + pose.Tilt * 0.10f);
        Turn("chest", x * 0.10f - lagging, 0.02f + breath * 0.010f, -sway * 0.010f + pose.Tilt * 0.15f);
        Turn("neck", x * 0.20f, y * 0.12f, x * 0.02f + pose.Tilt * 0.45f - 0.03f);
        Turn("head", x * 0.34f, y * 0.20f + MathF.Sin(t * 0.9f + 0.7f) * 0.012f * life + (look == "gone" ? -0.16f : 0), x * 0.05f + pose.Tilt * 0.75f - 0.05f);
        Turn("leftEye", _eyes.X * 0.17f, -_eyes.Y * 0.11f, 0);
        Turn("rightEye", _eyes.X * 0.17f, -_eyes.Y * 0.11f, 0);

        // Her right hand greets, her left arm hangs a little away from the skirt. From time to time she waves.
        var again = t % 13f;
        var (much, swing) = again is > 1.2f and < 3.6f ? (MathF.Pow(MathF.Sin((again - 1.2f) / 2.4f * MathF.PI), 0.7f), MathF.Sin((again - 1.2f) * 9.2f)) : (0f, 0f);
        var late = again is > 1.2f and < 3.6f ? MathF.Sin((again - 1.2f) * 9.2f - 0.9f) : 0;
        var rest = MathF.Sin(t * 1.05f) * 0.014f * life;
        Turn("leftShoulder", 0, 0, breath * 0.008f - 0.03f);
        Turn("rightShoulder", 0, 0, -breath * 0.008f + 0.03f);
        Aim("rightUpperArm", "rightLowerArm", new(-0.50f - rest, -0.84f, 0.10f), new(-0.62f, 0.38f, 0.60f), 1);
        Aim("rightLowerArm", "rightHand", new(-0.16f + much * swing * 0.16f + rest, 0.93f, 0.30f), new(0.10f, -0.25f, 0.95f), 1);
        Aim("rightHand", "rightMiddleProximal", new(0.02f + much * late * 0.24f, 0.98f, 0.16f), new(0.10f, -0.14f, 0.98f), 1);
        Aim("leftUpperArm", "leftLowerArm", new(0.42f + rest, -0.90f, 0.02f), new(-0.85f, -0.42f, 0.18f), 1);
        Aim("leftLowerArm", "leftHand", new(0.40f + rest * 1.5f, -0.88f, 0.24f), new(-0.75f, -0.42f, -0.42f), 1);
        Aim("leftHand", "leftMiddleProximal", new(0.56f, -0.78f, 0.24f), new(-0.62f, -0.66f, -0.40f), 1);
        foreach (var (finger, bend) in ((string, float)[])[("Index", 0.10f), ("Middle", 0.16f), ("Ring", 0.24f), ("Little", 0.30f)])
        {
            Curl("left" + finger, 1, bend * 1.35f + 0.10f);
            Curl("right" + finger, -1, bend * 0.45f);
        }
        Turn("leftUpperLeg", 0.02f, 0, -0.012f);
        Turn("rightUpperLeg", -0.02f, 0.02f, 0.012f);
    }

    private void Curl(string finger, int side, float much)
    {
        foreach (var joint in (string[])["Proximal", "Intermediate", "Distal"])
            if (_model.Bones.TryGetValue(finger + joint, out var n)) _turn[n] = Quaternion.CreateFromAxisAngle(Vector3.UnitZ, -side * much);
    }

    /// <summary>
    /// Points a bone somewhere, whatever way it points at rest (some models stand like a T, some like an A), with the palm towards a side.
    /// The palm of a model at rest looks down.
    /// </summary>
    private void Aim(string bone, string next, Vector3 to, Vector3 palm, float much)
    {
        if (!_model.Bones.TryGetValue(bone, out var n) || _model.BoneAt(next) is not { } tip) return;
        var from = Vector3.Normalize(tip - _model.Nodes[n].World.Translation);
        var parent = Quaternion.Identity;
        for (var p = _model.Nodes[n].Parent; p >= 0; p = _model.Nodes[p].Parent) if (_turn.TryGetValue(p, out var q)) parent = q * parent;       // the turns of all above, nearest first
        var back = Quaternion.Inverse(parent);
        var rest = Base(from, -Vector3.UnitY);
        var goal = Base(Vector3.Normalize(Vector3.Transform(to, back)), Vector3.Transform(palm, back));
        _turn[n] = Quaternion.Slerp(Quaternion.Identity, Quaternion.CreateFromRotationMatrix(Matrix4x4.Transpose(rest) * goal), much);
    }

    private static Matrix4x4 Base(Vector3 along, Vector3 up)
    {
        up = Vector3.Normalize(up - along * Vector3.Dot(up, along));
        var side = Vector3.Cross(along, up);
        return new(along.X, along.Y, along.Z, 0, up.X, up.Y, up.Z, 0, side.X, side.Y, side.Z, 0, 0, 0, 0, 1);
    }

    private static Matrix4x4 Around(Vector3 at, Matrix4x4 turn) => Matrix4x4.CreateTranslation(-at) * turn * Matrix4x4.CreateTranslation(at);

    // ---------------------------------------------------------------- what hangs
    private Vector3 Rest(SpringJoint j) => j.Tail >= 0 ? _model.Nodes[j.Tail].World.Translation : Vector3.Transform(j.TailOffset, _model.Nodes[j.Node].World);

    private void Place(Matrix4x4 root, float step)
    {
        foreach (var i in _order)
        {
            var node = _model.Nodes[i];
            var above = node.Parent >= 0 ? _moved[node.Parent] : root;
            var turned = node.Parent >= 0 ? _turned[node.Parent] : Quaternion.CreateFromRotationMatrix(root);
            var at = node.World.Translation;
            if (_hangs.TryGetValue(i, out var h)) _turn[i] = Swing(h.Chain, h.Joint, at, above, turned, step);
            if (_turn.TryGetValue(i, out var q) && q != Quaternion.Identity)
            {
                _moved[i] = Around(at, Matrix4x4.CreateFromQuaternion(q)) * above;
                _turned[i] = turned * q;                                      // in this library a * b turns by b first
            }
            else (_moved[i], _turned[i]) = (above, turned);
        }
    }

    private Quaternion Swing(int chain, int joint, Vector3 at, Matrix4x4 above, Quaternion turned, float step)
    {
        var j = _model.Springs[chain].Joints[joint];
        var rest = Rest(j) - at;
        var length = rest.Length();
        if (length < 1e-5f) return Quaternion.Identity;
        var root = Vector3.Transform(at, above);
        var wanted = Vector3.Transform(rest / length, turned);
        var (now, before) = _tips[chain][joint];
        if (step > 0)
        {
            var even = step * 60;
            var next = now + (now - before) * (1 - j.Drag) + wanted * (j.Stiffness * step) + j.GravityDirection * (j.Gravity * step);
            next = root + Unit(next - root, wanted) * length;
            foreach (var c in _model.Springs[chain].Colliders)
            {
                var middle = Vector3.Transform(Vector3.Transform(c.Offset, _model.Nodes[c.Node].World), _moved[c.Node]);
                if (c.End is { } e)
                {
                    var other = Vector3.Transform(Vector3.Transform(e, _model.Nodes[c.Node].World), _moved[c.Node]);
                    var line = other - middle;
                    middle += line * Math.Clamp(Vector3.Dot(next - middle, line) / Math.Max(line.LengthSquared(), 1e-9f), 0, 1);
                }
                var (away, near) = (next - middle, c.Radius + j.Radius);
                if (away.LengthSquared() < near * near) next = root + Unit(middle + Unit(away, wanted) * near - root, wanted) * length;
            }
            _tips[chain][joint] = (next, now + (next - now) * (1 - Math.Min(1, even)));
            now = next;
        }
        // how the rest has to turn, seen from what it hangs on
        var local = Vector3.Transform(Unit(now - root, wanted), Quaternion.Inverse(turned));
        return Arc(rest / length, local);
    }

    private static Vector3 Unit(Vector3 v, Vector3 other) => v.LengthSquared() > 1e-12f ? Vector3.Normalize(v) : other;

    private static Quaternion Arc(Vector3 a, Vector3 b)
    {
        var d = Vector3.Dot(a, b);
        if (d > 0.999999f) return Quaternion.Identity;
        if (d < -0.9999f) return Quaternion.CreateFromAxisAngle(Vector3.UnitX, MathF.PI);
        var c = Vector3.Cross(a, b);
        return Quaternion.Normalize(new(c.X, c.Y, c.Z, 1 + d));
    }
}
