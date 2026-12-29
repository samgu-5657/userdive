using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using Avalonia.Controls;

namespace Userdive.Desktop;

/// <summary>The few things only Windows itself can do for our windows. No input is ever sent from here.</summary>
[SupportedOSPlatform("windows")]
internal static partial class Win
{
    private const int ExStyle = -20;
    private const nint Through = 0x20, ToolWindow = 0x80, Layered = 0x80000, NoActivate = 0x8000000;

    public static nint Handle(Window window) => window.TryGetPlatformHandle()?.Handle ?? 0;

    /// <summary>Never takes the keyboard from the window in front, and is in no list of windows.</summary>
    public static void StayAside(nint window) => Set(window, Get(window) | NoActivate | ToolWindow);

    /// <summary>Clicks reach whatever is below. Windows only looks past a window that is layered as well.</summary>
    public static void LetThrough(nint window, bool on)
    {
        var style = Get(window);
        Set(window, on ? style | Through | Layered : style & ~Through);
        if (on) SetLayeredWindowAttributes(window, 0, 255, 2);
    }

    public static bool IsOnTop(nint window) => (Get(window) & 0x8) != 0;

    /// <summary>The assistant looks at pictures of the screen: it must not see itself in them.</summary>
    public static bool HideFromPictures(nint window) => SetWindowDisplayAffinity(window, 0x11);

    /// <summary>Windows refuses the front to a program in the background, unless it shares the input state of the window there.</summary>
    public static void ToFront(nint window)
    {
        var front = GetForegroundWindow();
        if (front == window) return;
        uint ours = GetCurrentThreadId(), theirs = front == 0 ? 0 : GetWindowThreadProcessId(front, out _);
        var joined = theirs != 0 && theirs != ours && AttachThreadInput(ours, theirs, true);
        BringWindowToTop(window);
        SetForegroundWindow(window);
        if (joined) AttachThreadInput(ours, theirs, false);
    }

    /// <summary>The icon of the program; if it was built without one, that of the installer of this Windows. Read here, not shipped with us.</summary>
    public static unsafe void ShowIcon(nint window)
    {
        var own = Environment.ProcessPath ?? "";
        var file = PrivateExtractIconsW(own, 0, 0, 0, null, null, 0, 0) is > 0 and < uint.MaxValue ? own : Path.Combine(Environment.SystemDirectory, "msiexec.exe");
        foreach (var (kind, size) in ((int, int)[])[(0, 32), (1, 256)])           // small, big
        {
            nint icon = 0;
            uint id = 0;
            if (PrivateExtractIconsW(file, 0, size, size, &icon, &id, 1, 0) is > 0 and < uint.MaxValue && icon != 0)
                SendMessageW(window, 0x80, kind, icon);
        }
    }

    public static bool ShowRunning(string title)
    {
        var window = FindWindowW(null, title);
        if (window == 0) return false;
        ShowWindow(window, 9);
        ToFront(window);
        return true;
    }

    public static nint At(int x, int y) => GetAncestor(WindowFromPoint(new Spot { X = x, Y = y }), 2);
    public static nint Front() => GetForegroundWindow();

    /// <summary>Where the mouse is, so that she can look at it. Read only.</summary>
    public static Avalonia.PixelPoint? Mouse() => GetCursorPos(out var at) ? new Avalonia.PixelPoint(at.X, at.Y) : null;

    private static nint Get(nint window) => GetWindowLongPtrW(window, ExStyle);
    private static void Set(nint window, nint style) => SetWindowLongPtrW(window, ExStyle, style);

    [StructLayout(LayoutKind.Sequential)] private struct Spot { public int X, Y; }

    [LibraryImport("user32")] private static partial nint GetWindowLongPtrW(nint window, int index);
    [LibraryImport("user32")] private static partial nint SetWindowLongPtrW(nint window, int index, nint value);
    [LibraryImport("user32")] [return: MarshalAs(UnmanagedType.Bool)] private static partial bool SetLayeredWindowAttributes(nint window, uint key, byte alpha, uint flags);
    [LibraryImport("user32")] [return: MarshalAs(UnmanagedType.Bool)] private static partial bool SetWindowDisplayAffinity(nint window, uint affinity);
    [LibraryImport("user32")] private static partial nint GetForegroundWindow();
    [LibraryImport("user32")] [return: MarshalAs(UnmanagedType.Bool)] private static partial bool SetForegroundWindow(nint window);
    [LibraryImport("user32")] [return: MarshalAs(UnmanagedType.Bool)] private static partial bool BringWindowToTop(nint window);
    [LibraryImport("user32")] private static partial uint GetWindowThreadProcessId(nint window, out uint process);
    [LibraryImport("user32")] [return: MarshalAs(UnmanagedType.Bool)] private static partial bool AttachThreadInput(uint one, uint other, [MarshalAs(UnmanagedType.Bool)] bool on);
    [LibraryImport("kernel32")] private static partial uint GetCurrentThreadId();
    [LibraryImport("user32")] private static partial nint SendMessageW(nint window, uint message, nint w, nint l);
    [LibraryImport("user32", StringMarshalling = StringMarshalling.Utf16)] private static unsafe partial uint PrivateExtractIconsW(string file, int index, int w, int h, nint* icons, uint* ids, uint count, uint flags);
    [LibraryImport("user32", StringMarshalling = StringMarshalling.Utf16)] private static partial nint FindWindowW(string? kind, string title);
    [LibraryImport("user32")] [return: MarshalAs(UnmanagedType.Bool)] private static partial bool ShowWindow(nint window, int how);
    [LibraryImport("user32")] private static partial nint WindowFromPoint(Spot at);
    [LibraryImport("user32")] [return: MarshalAs(UnmanagedType.Bool)] private static partial bool GetCursorPos(out Spot at);
    [LibraryImport("user32")] private static partial nint GetAncestor(nint window, uint which);
}
