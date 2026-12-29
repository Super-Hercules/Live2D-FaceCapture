"""Persistent local-only standby preferences. No capture, calibration or OBS state."""
from dataclasses import dataclass, field, asdict
from math import isfinite
from pathlib import Path
import json
import os
import tempfile

from .mapping import NEUTRAL
from .platform_support import configuration_root

MOTION_FIELDS = {
    "head_sway": ("头部摆动幅度", 0., 2., 1., .05, " 倍"),
    "body_sway": ("身体摆动幅度", 0., 2., 1., .05, " 倍"),
    "gaze_sway": ("视线游动幅度", 0., 2., 1., .05, " 倍"),
    "breath_strength": ("呼吸幅度", 0., 2., 1., .05, " 倍"),
    "breath_period": ("呼吸周期", 2., 12., 4.6, .2, " 秒"),
    "motion_speed": ("摆动速度", .25, 2., 1., .05, " 倍"),
    "blink_rate": ("眨眼频率", 0., 2., 1., .05, " 倍"),
}


@dataclass
class IdleProfile:
    enabled: bool = True
    pose: dict[str, float] = field(default_factory=dict)
    head_sway: float = 1.
    body_sway: float = 1.
    gaze_sway: float = 1.
    breath_strength: float = 1.
    breath_period: float = 4.6
    motion_speed: float = 1.
    blink_rate: float = 1.

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw, dict):
            return cls()
        result = cls()
        if type(raw.get("enabled")) is bool:
            result.enabled = raw["enabled"]
        pose = raw.get("pose")
        if isinstance(pose, dict):
            for key, value in pose.items():
                if key in NEUTRAL and number(value):
                    # Native model bounds are applied on use; reject absurd
                    # values so malformed configs never reach the renderer.
                    result.pose[key] = float(max(-1000., min(1000., value)))
        for key, (_, low, high, default, _, _) in MOTION_FIELDS.items():
            value = raw.get(key)
            setattr(result, key, min(high, max(low, value)) if number(value) else default)
        return result


def number(value):
    return type(value) in (int, float) and isfinite(value)


def config_path():
    root = configuration_root()
    return root/"live2d-facecapture"/"idle.json"


def load_profile(path=None):
    path = Path(path) if path is not None else config_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return IdleProfile.from_dict(raw)
    except (OSError, ValueError, TypeError, OverflowError):
        return IdleProfile()


def save_profile(profile, path=None):
    path = Path(path) if path is not None else config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Replace atomically; retain last valid document on failure.
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".idle-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": 1, **asdict(profile)}, f, ensure_ascii=False,
                      indent=2, allow_nan=False)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
