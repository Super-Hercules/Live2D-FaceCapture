"""Local, successful model selections and an optional host-supplied model catalog."""
import json
import os
from pathlib import Path
import tempfile

from .assets import Problem, inspect_model
from .idle_profile import config_path

LIMIT = 20


def history_path():
    return config_path().with_name("models.json")


def model_path(value):
    try:
        path = Path(value).expanduser()
        return path.resolve() if path.name.lower().endswith(".model3.json") else None
    except (OSError, RuntimeError, TypeError, ValueError):
        return None


def unique_models(values):
    result = []
    for value in values:
        if (path := model_path(value)) is not None and path not in result:
            result.append(path)
    return result


def read_history(path=None):
    try:
        obj = json.loads(Path(path or history_path()).read_text(encoding="utf-8"))
        recent = obj.get("recent", []) if isinstance(obj, dict) else []
        return unique_models(x for x in recent[:LIMIT] if isinstance(x, str) and Path(x).is_absolute()) if isinstance(recent, list) else []
    except (OSError, ValueError, TypeError):
        return []


def write_history(recent, path=None):
    dest = Path(path or history_path())
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".models-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "recent": [str(p) for p in unique_models(recent)[:LIMIT]]},
                      f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def remember(path, recent):
    """Call only after a successful native-render response."""
    return unique_models([path, *recent])[:LIMIT]


def usable(path):
    try:
        inspect_model(path)
        return True
    except (OSError, Problem, ValueError, TypeError):
        return False


def startup_model(explicit, fallback, recent=None):
    if explicit is not None:
        return explicit.expanduser().absolute()
    for path in (read_history() if recent is None else recent):
        if usable(path):
            return path
    return fallback.expanduser().absolute()


def display_name(path):
    stem = path.name.removesuffix(".model3.json")
    folder = path.parent.name
    if folder in ("runtime", "runtime_4k") and len(path.parts) >= 4:
        return f"{path.parent.parent.parent.name} · {path.parent.parent.name} · {stem}"
    return stem if folder == stem else f"{folder} · {stem}"


def choices(recent, catalog, current=None):
    """No disk-wide scan. Only user-opened and host-catalog files."""
    recent = [p for p in unique_models(recent) if p.is_file()]
    catalog = [p for p in unique_models(catalog) if p.is_file() and p not in recent]
    result = [(p, "最近") for p in recent] + [(p, "本地") for p in catalog]
    if current is not None and current not in [p for p, _ in result] and current.is_file():
        result.insert(0, (current, "当前"))
    return result
