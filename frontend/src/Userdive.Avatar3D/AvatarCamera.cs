using Microsoft.Xna.Framework;
using Userdive.App.Controls.Avatar;

namespace Userdive.Avatar3D;

/// <summary>The camera of <see cref="AvatarStage"/> in the words of MonoGame.</summary>
public static class AvatarCamera
{
    public static (Matrix View, Matrix Projection) Build(LoadedAvatarModel model, AvatarVariant variant, bool faceCrop, int width, int height)
    {
        var (view, projection, _) = AvatarStage.Build(model, variant, faceCrop, width, height);
        return (view, projection);
    }
}
