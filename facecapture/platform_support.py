"""Small platform boundary: no camera, GUI, or SDK initialization here."""
import os
from pathlib import Path
import sys


def platform_name():
    return sys.platform


def is_linux():
    return platform_name().startswith("linux")


def is_windows():
    return platform_name() == "win32"


def graphical_session():
    # Windows does not use X11/Wayland environment variables.
    return not is_linux() or any(os.getenv(k) for k in (
        "WAYLAND_DISPLAY", "DISPLAY", "QT_QPA_PLATFORM"))


def configuration_root():
    override = os.getenv("XDG_CONFIG_HOME")
    if override:
        return Path(override)
    if is_windows():
        local = os.getenv("LOCALAPPDATA") or os.getenv("APPDATA")
        return Path(local) if local else Path.home() / "AppData" / "Local"
    return Path.home() / ".config"


def camera_ids():
    """Linux lists V4L2 device names. Else offer candidate indices only."""
    if is_linux():
        return sorted(int(p.name[5:]) for p in Path("/dev").glob("video[0-9]*")
                      if p.name[5:].isdigit() and int(p.name[5:]) <= 255)
    return list(range(4))  # editable candidates; not probed devices


def camera_label():
    return "/dev/video" if is_linux() else "摄像头编号"


def camera_name(device):
    return f"/dev/video{device}" if is_linux() else f"摄像头 {device}"
