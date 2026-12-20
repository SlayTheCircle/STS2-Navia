using System;
using System.IO;
using System.Linq;
using System.Reflection;
using MegaCrit.Sts2.Core.Logging;
using MegaCrit.Sts2.Core.Modding;

namespace Sts2Mod.Foreseer;

// Shared by all seven independently packaged adapters.
internal sealed record ForeseerRuntime(Assembly Assembly, string Version)
{
    private const string ModId = "RandomForeseer";
#if MOD_GAME_0115_0
    private static readonly Version Minimum = new(0, 20, 0);
#elif MOD_GAME_0114_0
    private static readonly Version Minimum = new(0, 17, 0);
#else
    private static readonly Version Minimum = new(0, 13, 21);
#endif

    public static ForeseerRuntime? Resolve(string adapterId, out string status)
    {
        var loaded = ModManager.GetLoadedMods().Where(mod => mod.manifest?.id == ModId).ToArray();
        if (loaded.Length == 0)
        {
            status = "absent";
            return null;
        }
        if (loaded.Length > 1)
        {
            status = "binding-failed";
            Log.Warn($"[{adapterId}] Multiple loaded Random Foreseer entries; prediction adapter disabled.");
            return null;
        }

        var mod = loaded[0];
        string? version = mod.manifest?.version;
        if (!System.Version.TryParse(version, out var parsed)
            || parsed.Revision >= 0 || parsed < Minimum || parsed.Major != Minimum.Major || parsed.Minor != Minimum.Minor)
        {
            status = "unsupported-version";
            Log.Warn($"[{adapterId}] Random Foreseer {version ?? "unknown"} is outside the supported {Minimum.Major}.{Minimum.Minor} series starting at {Minimum}; prediction adapter disabled.");
            return null;
        }

        // Workshop loads a bootstrap assembly and then the selected payload from lib/.
        var assemblies = AppDomain.CurrentDomain.GetAssemblies().Where(assembly =>
            !assembly.IsDynamic && assembly.GetName().Name == ModId && IsInsideMod(mod.path, assembly.Location)).ToArray();
        if (assemblies.Length != 1)
        {
            status = "binding-failed";
            Log.Warn($"[{adapterId}] Random Foreseer {version}: expected one prediction assembly in {mod.path}, found {assemblies.Length}; prediction adapter disabled.");
            return null;
        }

        status = "active-" + version;
        return new(assemblies[0], version!);
    }

    internal const BindingFlags Members = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.Instance;

    public static MethodInfo RequireMethod(Type type, string name, Type? result, params Type[] parameters)
    {
        var method = type.GetMethod(name, Members, null, parameters, null);
        if (method is null || (result is not null && method.ReturnType != result))
        { throw new MissingMethodException(type.FullName, name); }
        return method;
    }

    public static Type RequireProperty(Type type, string name, Type? result = null)
    {
        var property = type.GetProperty(name, Members);
        if (property?.GetMethod is null || (result is not null && !result.IsAssignableFrom(property.PropertyType)))
        { throw new MissingMemberException(type.FullName, name); }
        return property.PropertyType;
    }

    private static bool IsInsideMod(string directory, string file)
    {
        if (string.IsNullOrEmpty(file)) { return false; }
        string relative = Path.GetRelativePath(directory, file);
        return !Path.IsPathRooted(relative) && relative != ".."
            && !relative.StartsWith(".." + Path.DirectorySeparatorChar, StringComparison.Ordinal);
    }
}
