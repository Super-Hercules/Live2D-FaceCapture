"""Spawn workers for native code. Small control packets, one shared RGBA frame."""
import multiprocessing as mp
import os
from time import monotonic, sleep

from .assets import Problem, require
from .camera_preferences import ROTATIONS
from .detector import Detector, DetectorError
from .mapping import NEUTRAL, native_width
from .render import Renderer, SIZE

CONTEXT = mp.get_context("spawn")


def rotate_frame(cv, frame, rotation):
    """Rotate the actual input pixels before face detection; degrees clockwise."""
    require(type(rotation) is int and rotation in ROTATIONS, "摄像头旋转角度无效")
    if rotation == 0:
        return frame
    code = {90: cv.ROTATE_90_CLOCKWISE, 180: cv.ROTATE_180,
            270: cv.ROTATE_90_COUNTERCLOCKWISE}[rotation]
    return cv.rotate(frame, code)


def capture(pipe, device, task_path, rotation=0):
    require(type(device) is int and 0 <= device <= 255, "设备编号应为 0 至 255")
    require(type(rotation) is int and rotation in ROTATIONS, "摄像头旋转角度无效")
    # Validate dependencies and weights before any attempt to access a device.
    with Detector(str(task_path)) as detector:
        if pipe.poll():
            return
        cv = detector.cv2
        camera = cv.VideoCapture(device, cv.CAP_V4L2)
        try:
            require(camera.isOpened(), f"无法打开 /dev/video{device}，请检查编号、权限和占用")
            camera.set(cv.CAP_PROP_BUFFERSIZE, 1)
            camera.set(cv.CAP_PROP_FRAME_WIDTH, 640)
            camera.set(cv.CAP_PROP_FRAME_HEIGHT, 480)
            last_ms, failures = -1, 0
            while not pipe.poll():
                ok, bgr = camera.read()
                stamp = monotonic()
                if not ok or bgr is None:
                    failures += 1
                    require(failures < 8, "连续读取摄像头失败，设备可能已断开")
                    pipe.send((stamp, None))
                    sleep(.04)
                    continue
                failures = 0
                last_ms = max(last_ms + 1, int(stamp * 1000))
                sample = detector.detect(rotate_frame(cv, bgr, rotation), last_ms)
                del bgr
                pipe.send((stamp, sample))
        finally:
            camera.release()


def render(pipe, path, buffer, size=SIZE):
    renderer = Renderer(size)
    try:
        specs, label = renderer.load(path)
        targets, dt = native_width(NEUTRAL, specs), 1 / 60
        # The parent copies the image before sending the next request.
        while True:
            values = renderer.frame(targets, dt, buffer)
            pipe.send((specs, label, values))
            specs = None
            targets, dt = pipe.recv()
    except (EOFError, BrokenPipeError, Problem):
        raise
    except Exception:
        raise Problem(renderer.stage + "失败，请检查模型、Python 依赖和 GL 驱动") from None
    finally:
        renderer.close()


def _serve(pipe, function, args):
    # Native libraries may log user paths. Only forward our own diagnostics.
    with open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
    try:
        function(pipe, *args)
    except (EOFError, BrokenPipeError):
        pass
    except (DetectorError, Problem) as exc:
        pipe.send(str(exc))
    except Exception:
        pipe.send("采集或原生后端异常，请检查设备、驱动和 Python 依赖")
    finally:
        pipe.close()


class Worker:
    """Polling and graceful shutdown never wait for camera reads in the GUI."""
    def __init__(self, function, *args):
        self.pipe, child = CONTEXT.Pipe()
        self.process = CONTEXT.Process(target=_serve, args=(child, function, args), daemon=True)
        try:
            self.process.start()
        finally:
            child.close()
        self.stopping = None
        self.deadline = monotonic() + 60

    def receive(self, wait=0):
        try:
            if not self.pipe.poll(wait):
                require(monotonic() < self.deadline, "子进程长时间无响应，已停止")
                return None
            packet = self.pipe.recv()
        except (EOFError, OSError):
            raise Problem("子进程已退出，请检查设备、运行库与驱动") from None
        if isinstance(packet, str):
            raise Problem(packet)
        self.deadline = monotonic() + 5
        return packet

    def stop(self):
        if self.stopping is None:
            self.stopping = monotonic()
            self.pipe.close()  # EOF for render.recv() or capture.poll()

    def reap(self):
        if not self.process.is_alive():
            self.process.join(0)
            self.process.close()
            return True
        elapsed = monotonic() - self.stopping
        if elapsed > 1.5:
            self.process.kill()
        elif elapsed > .75:
            self.process.terminate()
        return False

    def close(self):
        self.stop()
        while not self.reap():
            self.process.join(.05)


class RenderWorker(Worker):
    def __init__(self, path, size=SIZE):
        self.size = size
        self.buffer = CONTEXT.RawArray("B", size[0] * size[1] * 4)
        super().__init__(render, path, self.buffer, size)

    def request(self, targets, dt):
        try:
            self.pipe.send((targets, dt))
        except (EOFError, OSError):
            raise Problem("渲染进程失去连接") from None
