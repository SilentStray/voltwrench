"""Per-user Windows installation: %LOCALAPPDATA%\\VoltWrench, Start Menu shortcut, and Installed Apps entry.

Registers HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\VoltWrench (no admin required)
so VoltWrench appears in Windows Settings -> Apps -> Installed apps and can be uninstalled cleanly
without touching the user's downloaded manuals or repair logs in data/.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\VoltWrench"


def is_windows() -> bool:
    return sys.platform == "win32"


def install_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "VoltWrench"


def installed_exe() -> Path:
    return install_dir() / "VoltWrench.exe"


def shortcut_path() -> Path:
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "VoltWrench.lnk"


def _read_registry() -> dict | None:
    if not is_windows():
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0, winreg.KEY_READ) as k:
            out = {}
            for name in ("DisplayName", "DisplayVersion", "InstallLocation", "UninstallString", "DisplayIcon"):
                try:
                    out[name] = winreg.QueryValueEx(k, name)[0]
                except FileNotFoundError:
                    pass
            return out
    except FileNotFoundError:
        return None


def _write_registry(exe: Path, version: str = __version__) -> None:
    if not is_windows():
        return
    import winreg
    size_kb = max(1, int(exe.stat().st_size // 1024)) if exe.exists() else 1024
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "VoltWrench")
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, version)
        winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, "VoltWrench (Open Source)")
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, f"{exe},0")
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(exe.parent))
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{exe}" --uninstall')
        winreg.SetValueEx(k, "URLInfoAbout", 0, winreg.REG_SZ, "https://github.com/SilentStray/voltwrench")
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, size_kb)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)


def _delete_registry() -> None:
    if not is_windows():
        return
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except FileNotFoundError:
        pass


def _create_shortcut(exe: Path) -> None:
    if not is_windows():
        return
    lnk = shortcut_path()
    lnk.parent.mkdir(parents=True, exist_ok=True)
    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{str(lnk).replace(chr(39), chr(39)*2)}'); "
        f"$s.TargetPath = '{str(exe).replace(chr(39), chr(39)*2)}'; "
        f"$s.WorkingDirectory = '{str(exe.parent).replace(chr(39), chr(39)*2)}'; "
        f"$s.IconLocation = '{str(exe).replace(chr(39), chr(39)*2)},0'; "
        "$s.Description = 'VoltWrench - local-first EV repair research assistant'; "
        "$s.Save()"
    )
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                   check=True, creationflags=flags)


def install_status() -> dict:
    supported = is_windows() and bool(getattr(sys, "frozen", False))
    reg = _read_registry()
    target = installed_exe()
    cur = Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None
    return {
        "supported": supported,
        "installed": bool(reg and target.exists()),
        "registered": bool(reg),
        "registered_version": reg.get("DisplayVersion") if reg else None,
        "install_path": str(target),
        "running_from_install": bool(cur and cur == target.resolve()) if target.exists() else False,
        "shortcut_exists": shortcut_path().exists() if is_windows() else False,
    }


def refresh_registry_version(version: str = __version__) -> None:
    """If VoltWrench is registered in Windows Installed Apps, keep its DisplayVersion in sync."""
    if not is_windows():
        return
    reg = _read_registry()
    target = installed_exe()
    if reg and target.exists():
        _write_registry(target, version)


def install_app(source_exe: Path | None = None, register_only: bool = False) -> dict:
    if not is_windows():
        raise RuntimeError("Windows installation is only supported on Windows.")
    if source_exe is None:
        if not getattr(sys, "frozen", False):
            raise RuntimeError("Installation requires running the standalone VoltWrench.exe.")
        source_exe = Path(sys.executable).resolve()
    else:
        source_exe = Path(source_exe).resolve()
    if not source_exe.exists():
        raise FileNotFoundError(f"Executable not found: {source_exe}")

    target = installed_exe()
    target.parent.mkdir(parents=True, exist_ok=True)
    if not register_only and source_exe != target.resolve():
        shutil.copy2(source_exe, target)
    _create_shortcut(target if target.exists() else source_exe)
    _write_registry(target if target.exists() else source_exe, __version__)
    return install_status()


def uninstall_app(delete_exe: bool = True) -> dict:
    if not is_windows():
        raise RuntimeError("Windows uninstallation is only supported on Windows.")
    lnk = shortcut_path()
    if lnk.exists():
        lnk.unlink(missing_ok=True)
    _delete_registry()
    target = installed_exe()
    if delete_exe and target.exists():
        cur = Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None
        if cur and cur == target.resolve():
            # Running from the installed exe: schedule removal after exit (data/ is preserved).
            pid = os.getpid()
            helper = Path(tempfile.gettempdir()) / f"voltwrench-uninstall-{pid}.ps1"
            helper.write_text(
                f"$target = '{str(target).replace(chr(39), chr(39)*2)}'\n"
                "for ($i=0; $i -lt 40; $i++) {\n"
                "  Start-Sleep -Milliseconds 500\n"
                "  try { if (Test-Path $target) { Remove-Item -Force $target -ErrorAction Stop }; break } catch {}\n"
                "}\n"
                "Remove-Item -Force $MyInvocation.MyCommand.Path -ErrorAction SilentlyContinue\n",
                encoding="utf-8",
            )
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass",
                              "-File", str(helper)], creationflags=flags, close_fds=True)
        else:
            target.unlink(missing_ok=True)
    return install_status()
