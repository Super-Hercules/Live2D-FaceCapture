"""Local paths and metadata. The native runtime remains authoritative for IDs."""
import json
import os
from importlib.machinery import PathFinder
from importlib.util import find_spec
from pathlib import Path

from .platform_support import is_windows

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "models/default/portrait.model3.json"
DEFAULT_TASK = ROOT / "models/face_landmarker.task"


class Problem(Exception):
    """Safe to display to the user, without paths or third-party logs."""


def require(test, message):
    if not test:
        raise Problem(message)


def available(name):
    runtime = os.environ.get("LIVE2D_RUNTIME")
    if runtime and name in ("pygame", "live2d") and PathFinder.find_spec(name, [runtime]):
        return True
    return find_spec(name) is not None


def driver():
    value = os.getenv("LIVE2D_GL") or ("pygame" if is_windows() or available("pygame") else "egl")
    require(value in ("pygame", "egl"), "LIVE2D_GL 只支持 pygame 或 egl")
    require(not is_windows() or value == "pygame", "Windows 使用 pygame-ce/WGL 后端；请设置 LIVE2D_GL=pygame")
    return value


def read_object(path, label):
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError, RecursionError):
        raise Problem(f"{label} 读取失败，请检查文件与 JSON 格式") from None
    require(isinstance(obj, dict), f"{label} 格式错误")
    return obj


def inspect_model(path: Path):
    """Return physics presence and optional display IDs, without loading the SDK."""
    require(path.name.lower().endswith(".model3.json") and path.is_file(),
            "请选择本地 .model3.json 模型文件")
    path = path.resolve()
    data = read_object(path, "模型")
    refs = data.get("FileReferences")
    require(data.get("Version") == 3 and isinstance(refs, dict), "模型需要 Cubism 3 文件引用")

    def local(name):
        require(isinstance(name, str) and name and ":" not in name
                and "\x00" not in name, "模型引用必须是目录内的相对路径")
        # Windows-authored model references may use either separator.
        if is_windows():
            name = name.replace("\\", "/")
        require("\\" not in name and not Path(name).is_absolute()
                and not name.startswith("/") and ".." not in Path(name).parts,
                "模型引用必须是目录内的相对路径")
        asset = (path.parent / name).resolve()
        require(asset.is_relative_to(path.parent) and asset.is_file() and asset.stat().st_size,
                "模型引用文件缺失、为空或越界")
        return asset

    with local(refs.get("Moc")).open("rb") as f:
        require(f.read(4) == b"MOC3", "Moc 文件头无效")
    textures = refs.get("Textures")
    require(isinstance(textures, list) and textures, "模型缺少纹理列表")
    for name in textures:
        local(name)
    for key in ("Physics", "Pose", "UserData"):
        if key in refs:
            local(refs[key])
    motions = refs.get("Motions", {})
    require(isinstance(motions, dict), "动作分组格式错误")
    for group in (refs.get("Expressions", []), *motions.values()):
        require(isinstance(group, list), "动作或表情列表格式错误")
        for entry in group:
            require(isinstance(entry, dict), "动作或表情格式错误")
            local(entry.get("File"))
            if "Sound" in entry:
                local(entry["Sound"])
    ids = None
    if "DisplayInfo" in refs:
        rows = read_object(local(refs["DisplayInfo"]), "CDI").get("Parameters", [])
        require(isinstance(rows, list), "CDI 参数列表格式错误")
        ids = {row["Id"] for row in rows
               if isinstance(row, dict) and isinstance(row.get("Id"), str)}
    return "Physics" in refs, ids
