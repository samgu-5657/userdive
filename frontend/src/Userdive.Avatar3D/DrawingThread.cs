using System.Collections.Concurrent;
using System.Runtime.InteropServices;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace Userdive.Avatar3D;

/// <summary>
/// The one thread that talks to OpenGL, with a device behind a window nobody ever sees. MonoGame remembers the first thread that used it
/// and accepts no other, so there is one for the whole program, however many renderers come and go.
/// </summary>
internal static class DrawingThread
{
    private static readonly BlockingCollection<Action<GraphicsDevice?>> Work = [];
    private static readonly Lock Gate = new();
    private static Thread? _thread;

    /// <summary>Why there is no device; empty as long as nothing went wrong.</summary>
    public static string Trouble { get; private set; } = "";

    public static void Do(Action<GraphicsDevice?> work)
    {
        lock (Gate)
            if (_thread is null)
            {
                _thread = new Thread(Run) { IsBackground = true, Name = "Userdive.Avatar3D" };
                _thread.Start();
            }
        Work.Add(work);
    }

    private static void Run()
    {
        HiddenGame? game = null;
        try
        {
            game = new HiddenGame();
            game.RunOneFrame();
            LetTheScreenSleep();
        }
        catch (Exception e) { Trouble = $"3D 渲染设备初始化失败：{e.Message}"; }
        foreach (var work in Work.GetConsumingEnumerable())
        {
            try { work(Trouble.Length == 0 ? game?.GraphicsDevice : null); }
            catch (Exception e) { System.Diagnostics.Debug.WriteLine($"Avatar3D: {e}"); }      // one bad picture; the thread goes on
        }
    }

    /// <summary>MonoGame is made for games and keeps the screen awake. An assistant that is only looked at must not.</summary>
    private static unsafe void LetTheScreenSleep()
    {
        foreach (var name in (string[])["SDL2.dll", "libSDL2-2.0.so.0", "libSDL2-2.0.0.dylib", "SDL2"])
            if (NativeLibrary.TryLoad(name, typeof(DrawingThread).Assembly, null, out var sdl) && NativeLibrary.TryGetExport(sdl, "SDL_EnableScreenSaver", out var call))
            {
                ((delegate* unmanaged[Cdecl]<void>)call)();
                return;
            }
    }

    private sealed class HiddenGame : Game
    {
        public HiddenGame()
        {
            _ = new GraphicsDeviceManager(this) { PreferredBackBufferWidth = 16, PreferredBackBufferHeight = 16, GraphicsProfile = GraphicsProfile.HiDef, SynchronizeWithVerticalRetrace = false };
            Window.IsBorderless = true;
        }
        protected override void Draw(GameTime time) => SuppressDraw();
    }
}
