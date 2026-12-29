"""Remember the selected camera image rotation, not frames or calibration."""
import json
import os
from pathlib import Path
import tempfile

from .idle_profile import config_path

ROTATIONS = (0, 90, 180, 270)

def load_rotation(path=None):
    path = Path(path or config_path().with_name("camera.json"))
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("rotation")
        return value if type(value) is int and value in ROTATIONS else 0
    except (OSError, ValueError, TypeError, AttributeError):
        return 0

def save_rotation(value, path=None):
    if type(value) is not int or value not in ROTATIONS:
        raise ValueError("无效的画面旋转角度")
    path = Path(path or config_path().with_name("camera.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".camera-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "rotation": value}, f)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
