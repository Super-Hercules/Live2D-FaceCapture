"""Cross-platform local launcher. Camera startup requires an explicit UI action."""
import argparse
import multiprocessing
from pathlib import Path
import sys

from facecapture.assets import DEFAULT_TASK, FIXTURE, Problem
from facecapture.model_history import startup_model
from facecapture.platform_support import graphical_session


def main():
    parser = argparse.ArgumentParser(prog="python main.py", description="Live2D 本地面捕预览 · 摄像头仅由界面按钮开启")
    parser.add_argument("--model", type=Path, help="指定角色 .model3.json 路径（优先于上次使用）")
    parser.add_argument("--default-model", type=Path, default=FIXTURE, help="没有可用历史记录时的默认模型")
    parser.add_argument("--catalog-model", type=Path, action="append", default=[], help="可选的本地模型列表条目，可重复")
    parser.add_argument("--task", type=Path, default=DEFAULT_TASK, help="本地 face_landmarker.task 路径")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--doctor", action="store_true", help="检查环境、权重和模型引用，无需摄像头")
    mode.add_argument("--check", action="store_true", help="原生渲染自检，注入合成表情，无需摄像头")
    args = parser.parse_args()
    path = ((args.model or args.default_model).expanduser().absolute()
            if args.doctor or args.check else startup_model(args.model, args.default_model))
    task = args.task.expanduser().absolute()
    try:
        if args.doctor or args.check:
            from facecapture.diagnostics import doctor, check_render
            if args.doctor:
                return doctor(path, task)
            return check_render(path)
        try:
            from facecapture.gui import run
        except ImportError:
            raise Problem("无法导入 PySide6，请检查当前 Python 环境和 Qt6 依赖") from None
        if not graphical_session():
            raise Problem("找不到图形会话，请在 Linux 桌面启动，或使用 --doctor 检查环境")
        return run(path, task, catalog=args.catalog_model)
    except Problem as exc:
        print(exc, file=sys.stderr)
    except (OSError, RuntimeError):
        print("启动失败，请检查文件权限、解释器及系统资源", file=sys.stderr)
    return 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
