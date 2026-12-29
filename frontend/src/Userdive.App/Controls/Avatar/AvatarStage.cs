using System.Numerics;

namespace Userdive.App.Controls.Avatar;

/// <summary>Where she is looked at from: the whole of her, to the waist, or the face. The same cuts as the flat pictures have.</summary>
public static class AvatarStage
{
    private const float Lens = 0.30f;            // a long lens: hardly any perspective, as in a drawing

    public static (Matrix4x4 View, Matrix4x4 Projection, Vector3 Eye) Build(LoadedAvatarModel model, AvatarVariant variant, bool faceCrop, int width, int height)
    {
        var aspect = Math.Max(0.1f, width / (float)Math.Max(1, height));
        var top = model.BoundsMax.Y;
        Vector3 middle;
        float seen;
        if (model.BoneAt("head") is { } neck)
        {
            // measured from the joint of the head to the crown without what stands up from it: heads differ in size, not in what they are
            var eyes = ((model.BoneAt("leftEye") ?? neck + new Vector3(0, 0.07f, 0)) + (model.BoneAt("rightEye") ?? neck + new Vector3(0, 0.07f, 0))) / 2;
            var head = Math.Clamp((eyes.Y - neck.Y) * 3.4f, 0.16f, 0.34f);
            if (faceCrop) (middle, seen) = (new(0, neck.Y + head * 0.44f, 0), head * 1.62f);
            else if (variant == AvatarVariant.Bust) (middle, seen) = (new(0, neck.Y + head * 0.10f, 0), head * 2.62f);
            else (middle, seen) = (new(0, (Math.Min(model.BoundsMin.Y, 0) + top) / 2, 0), (top - Math.Min(model.BoundsMin.Y, 0)) * 1.035f);
        }
        else
        {
            var size = model.Size;
            (middle, seen) = (new(model.Center.X, model.BoundsMin.Y + size.Y * (faceCrop ? 0.73f : 0.52f), model.Center.Z), size.Y * (faceCrop ? 0.5f : 1.08f));
            seen = Math.Max(seen, size.X * (faceCrop ? 0.55f : 1.08f) / aspect);
        }
        var away = seen / 2 / MathF.Tan(Lens / 2);
        var eye = middle + new Vector3(0, 0, away);
        return (Matrix4x4.CreateLookAt(eye, middle, Vector3.UnitY), Matrix4x4.CreatePerspectiveFieldOfView(Lens, aspect, Math.Max(0.05f, away - 3), away + 3), eye);
    }
}
