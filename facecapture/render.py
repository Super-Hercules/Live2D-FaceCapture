"""Single-owner live2d-py 1.1.1 driver. Never call the idle motion loop."""
from dataclasses import dataclass
from importlib import import_module
import math
import os
import sys

from .assets import Problem, available, driver, inspect_model, require
from .mapping import NEUTRAL, OPTIONAL_LIPS
from .idle import SECONDARY
from .surface import Surface
from .platform_support import is_windows

SIZE = (768, 768)


@dataclass(frozen=True)
class Parameter:
    name: str
    low: float
    default: float
    high: float

    def __post_init__(self):
        require(all(map(math.isfinite, (self.low, self.default, self.high)))
                and self.low <= self.default <= self.high, f"{self.name} 的原生范围无效")

    def clamp(self, value):
        require(math.isfinite(value), f"{self.name} 的输入无效")
        return max(self.low, min(value, self.high))


def match_ids(ids):
    """Canonical key -> actual ID. Accept models that omit the Param prefix."""
    return {key: candidate for key in NEUTRAL
            if (candidate := key if key in ids else key.removeprefix("Param")) in ids}


def missing_message(keys):
    missing = [key for key in NEUTRAL if key not in keys and key not in OPTIONAL_LIPS]
    if missing:
        return "缺少 " + "、".join(missing) + "，已跳过。"
    return ""


def check_api(obj, names):
    for name in names.split():
        require(callable(getattr(obj, name, None)), f"缺少 {name}，请使用 live2d-py 1.1.1 兼容接口")


class Rig:
    def __init__(self, model, physics):
        self.model = model
        check_api(model, "GetParamIds GetParamMinById GetParamMaxById GetParamDefaultById "
                  "GetParamValueById SetParamById StopAllMotions Draw")
        model.StopAllMotions()
        for name in ("SetAutoBlink", "SetAutoBreath"):
            if callable(setter := getattr(model, name, None)):
                setter(False)
        self.physics = physics and callable(getattr(model, "UpdatePhysics", None))
        ids = match_ids(set(model.GetParamIds()))
        require(ids, "模型没有可驱动的面部参数，请检查 Cubism 参数 ID")
        self.specs = {k: Parameter(pid, float(model.GetParamMinById(pid)),
                                   float(model.GetParamDefaultById(pid)),
                                   float(model.GetParamMaxById(pid))) for k, pid in ids.items()}
        all_ids = set(model.GetParamIds())
        self.idle_specs = {}
        for key in SECONDARY:
            pid = key if key in all_ids else key.removeprefix("Param")
            if pid in all_ids:
                self.idle_specs[key] = Parameter(pid, float(model.GetParamMinById(pid)),
                    float(model.GetParamDefaultById(pid)), float(model.GetParamMaxById(pid)))

    def draw(self, targets, dt):
        m = self.model
        for key, p in self.specs.items():
            m.SetParamById(p.name, p.clamp(targets[key]))
        for key, p in self.idle_specs.items():
            m.SetParamById(p.name, p.clamp(p.default + targets.get(key, 0.)))
        if self.physics:
            m.UpdatePhysics(max(.001, min(dt, .1)))
        m.Draw()
        actual = {k: float(m.GetParamValueById(p.name)) for k, p in self.specs.items()}
        require(all(map(math.isfinite, actual.values())), "模型参数读回异常")
        return actual


class Renderer:
    def __init__(self, size=SIZE):
        self.size = size
        self.surface = Surface()
        self.lib = self.rig = None
        self.dll_directory = None
        self.stage = "模型检查"

    def load(self, path):
        physics, _ = inspect_model(path)
        self.stage = "导入 live2d-py"
        if root := os.environ.get("LIVE2D_RUNTIME"):
            sys.path.insert(0, root)
            if is_windows() and hasattr(os, "add_dll_directory"):
                self.dll_directory = os.add_dll_directory(os.path.abspath(root))
        require(available("live2d"), "找不到 live2d-py，请检查 LIVE2D_PYTHON 或 LIVE2D_RUNTIME")
        require(available("OpenGL"), "缺少 PyOpenGL")
        backend = driver()
        if is_windows():
            os.environ["PYOPENGL_PLATFORM"] = "win32"
        lib = import_module("live2d")
        check_api(lib, "init glInit Model clearBuffer dispose")
        lib.init()
        self.lib = lib
        self.stage = f"创建 OpenGL 上下文（{backend}）"
        self.surface.open(backend)
        require(lib.glInit() is not False, "glInit 失败，请检查 OpenGL 驱动")
        self.stage = "原生模型加载"
        model = lib.Model()
        check_api(model, "LoadModelJson Resize")
        require(model.LoadModelJson(str(path.resolve())) is not False, "运行库拒绝加载模型")
        model.Resize(*self.size)
        self.stage = "读取参数范围"
        self.rig = Rig(model, physics)
        status = "原生物理" if self.rig.physics else ("缺少 UpdatePhysics" if physics else "无物理文件")
        return self.rig.specs, f"{backend.upper()} · {status}"

    def frame(self, targets, dt, buffer):
        self.stage = "绘制与读回"
        self.surface.bind(self.size)
        self.lib.clearBuffer(0., 0., 0., 0.)
        actual = self.rig.draw(targets, dt)
        memoryview(buffer).cast("B")[:] = self.surface.pixels()
        return actual

    def close(self):
        self.rig = None
        try:
            if self.lib:
                self.lib.dispose()
        finally:
            try:
                self.surface.close()
            finally:
                if self.dll_directory is not None:
                    self.dll_directory.close()
                    self.dll_directory = None
