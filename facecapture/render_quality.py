"""Render quality selection, independent of window size and camera input."""
import json
from pathlib import Path
import os
import tempfile

from .idle_profile import config_path

OPTIONS=(0,768,1536,2048,3072)

def size_for(path, choice=0):
    if choice not in OPTIONS:
        raise ValueError("unsupported render quality")
    n=choice
    if not n:
        parts=Path(path).parts
        n=2048 if any(p.startswith("Full-") for p in parts) else (
            1536 if any(p.startswith("Bust-") for p in parts) else 768)
    return (n,n)

def load_quality(path=None):
    path=Path(path or config_path().with_name("render-quality.json"))
    try:
        n=json.loads(path.read_text(encoding="utf-8")).get("quality")
        return n if type(n) is int and n in OPTIONS else 0
    except (OSError,ValueError,TypeError,AttributeError):
        return 0

def save_quality(value,path=None):
    if type(value) is not int or value not in OPTIONS:
        raise ValueError("unsupported render quality")
    path=Path(path or config_path().with_name("render-quality.json"))
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=".quality-",suffix=".json")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump({"version":1,"quality":value},f)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
