"""Read-only checks. Neither command constructs a camera object."""
from contextlib import closing
from hashlib import file_digest
from importlib import metadata
import platform
from zipfile import BadZipFile, ZipFile

from .assets import Problem, available, driver, inspect_model, require
from .detector import Detector
from .mapping import Mapper, NEUTRAL, native_width
from .render import match_ids, missing_message
from .render_quality import size_for
from .sample import Sample
from .workers import Worker, RenderWorker


def _load_detector(pipe, path):
    with Detector(str(path)):
        pipe.send(True)


def _receive(worker):
    while (packet := worker.receive(.1)) is None:
        pass
    return packet


def weight_report(task):
    """Identify a local download for comparison with its publisher's terms."""
    with task.open("rb") as stream:
        print("本地权重 SHA-256", file_digest(stream, "sha256").hexdigest())
    try:
        with ZipFile(task) as archive:
            notices = sum(name.rsplit("/", 1)[-1].lower().startswith(("license", "notice"))
                          for name in archive.namelist())
    except BadZipFile:
        notices = 0
    print(f"权重包内发现 {notices} 个 LICENSE / NOTICE 条目，请按下载版本核对模型卡及许可。")


def doctor(path, task):
    print(f"Python {platform.python_version()} · 不打开摄像头")
    backend = driver()
    print("OpenGL 后端", backend)
    required = {
        "PySide6": ["PySide6", "PySide6-Essentials"], "OpenGL": ["PyOpenGL"], "live2d": ["live2d-py"],
        "numpy": ["numpy"], "cv2": ["opencv-python", "opencv-contrib-python",
                                    "opencv-python-headless", "opencv-contrib-python-headless"],
        "mediapipe": ["mediapipe"],
    }
    if backend == "pygame":
        required["pygame"] = ["pygame-ce", "pygame"]
    absent = set()
    for module, packages in required.items():
        if not available(module):
            absent.add(module)
            print("缺少模块", module, f"（{packages[0]}）")
            continue
        for name in packages:
            try:
                print("发现", name, metadata.version(name))
                break
            except metadata.PackageNotFoundError:
                continue
        else:
            print("发现模块", module, "（版本未知）")
    ready = not absent
    if not task.is_file() or not task.stat().st_size:
        ready = False
        print("缺少本地 face_landmarker.task，请用 --task 指定")
    else:
        try:
            weight_report(task)
            if not absent.intersection(("cv2", "mediapipe", "numpy")):
                with closing(Worker(_load_detector, task)) as detector:
                    _receive(detector)
                print("本地 Face Landmarker 初始化成功")
        except Problem as exc:
            ready = False
            print(exc)
        except OSError:
            ready = False
            print("无法读取本地权重或启动检测器")
    try:
        physics, ids = inspect_model(path)
        print("模型引用检查通过 ·", "有物理文件" if physics else "无物理文件")
        if ids is not None:
            matched = match_ids(ids)
            print(f"CDI 列出 {len(matched)}/{len(NEUTRAL)} 个目标参数（以运行时为准）")
            if warning := missing_message(matched):
                print("CDI", warning)
    except (Problem, OSError, RuntimeError) as exc:
        ready = False
        print(exc if isinstance(exc, Problem) else "无法检查模型文件")
    print("未执行原生渲染，请用 --check 验证。")
    return 0 if ready else 1


def check_render(path):
    print("合成表情渲染自检 · 摄像头关闭", flush=True)
    with closing(RenderWorker(path, size_for(path))) as worker:
        print(f"渲染分辨率 {worker.size[0]} × {worker.size[1]}")
        specs, label, neutral = _receive(worker)
        print(f"{label} · 运行库匹配 {len(specs)}/{len(NEUTRAL)}")
        if warning := missing_message(specs):
            print(warning)
        before = bytes(worker.buffer)
        alpha = before[3::4]
        require(alpha.count(0) < len(alpha), "初始画面完全透明，请检查模型和 GL")
        mapper = Mapper()
        sample = Sample(yaw=18, pitch=-10, roll=8, blink_l=.95, blink_r=.25,
                        brow_l=.4, brow_r=-.4, gaze_x=.45, gaze_y=-.3, smile=.7,
                        width=.78, opening=.28, jaw=.45, roundness=.4,
                        lip_upper=.48, lip_lower=.35, smile_l=.8, smile_r=.20, pucker=.55)
        for i in range(30):
            targets = mapper.step(sample, i / 60)
        worker.request(native_width(targets, specs), 1 / 60)
        _, _, actual = _receive(worker)
        for key, spec in specs.items():
            print(f"{spec.name} [{spec.low:g}, {spec.high:g}]  {neutral[key]:.3f} → {actual[key]:.3f}")
        require(any(abs(actual[k] - neutral[k]) > 1e-4 for k in actual), "未读到变化的参数")
        require(before != bytes(worker.buffer), "参数已变化，未读到像素变化")
    print("自检通过 · 参数与画面均发生变化")
    return 0
