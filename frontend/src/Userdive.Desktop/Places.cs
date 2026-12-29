namespace Userdive.Desktop;

/// <summary>Where the Python back end is and where the user's own files go.</summary>
public sealed record Places(string Python, string Backend, string Data, bool IsPackaged)
{
    public static Places Find()
    {
        var here = AppContext.BaseDirectory;
        // A .app keeps everything that is no program in Resources.
        foreach (var folder in (string[])[Path.Combine(here, "backend"), Path.GetFullPath(Path.Combine(here, "..", "Resources", "backend"))])
            if (Directory.Exists(Path.Combine(folder, "src", "bridge")))
                return new Places(Interpreter(Path.Combine(folder, "python")), folder, UserData(), true);

        for (var up = new DirectoryInfo(here); up is not null; up = up.Parent)
            if (Directory.Exists(Path.Combine(up.FullName, "src", "bridge")))
                return new Places(Environment.GetEnvironmentVariable("USERDIVE_PYTHON") ?? Venv(up.FullName), up.FullName, up.FullName, false);
        throw new DirectoryNotFoundException("安装不完整：没有找到 backend 文件夹");
    }

    public static string UserData()
    {
        var root = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData, Environment.SpecialFolderOption.Create);
        return Path.Combine(root, OperatingSystem.IsLinux() ? "userdive" : "Userdive");
    }

    private static string Interpreter(string python) =>
        OperatingSystem.IsWindows() ? Path.Combine(python, "python.exe") : Path.Combine(python, "bin", "python3");

    private static string Venv(string root) => OperatingSystem.IsWindows()
        ? Path.Combine(root, ".venv", "Scripts", "python.exe") : Path.Combine(root, ".venv", "bin", "python");
}
