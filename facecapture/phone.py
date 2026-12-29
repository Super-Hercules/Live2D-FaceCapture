"""User-controlled USB phone camera bridge. No image reads or background startup."""
try:
    import fcntl
except ImportError:
    fcntl = None
import os
from pathlib import Path
import shutil
import struct
from time import monotonic

from PySide6.QtCore import QObject, QProcess, QTimer, Signal, Slot

from .assets import Problem
from .platform_support import is_linux

DEVICE = Path("/dev/video42")
CARD = "Live2D Phone Camera"
# Accept the legacy label created by earlier program versions.
COMPATIBLE_CARDS = {CARD, "OnePlus Camera"}
# struct v4l2_capability (104 bytes), VIDIOC_QUERYCAP on Linux.
QUERYCAP = 0x80685600
CAP_CAPTURE, CAP_OUTPUT, CAP_DEVICE_CAPS = 1, 2, 0x80000000
SCRCPY_ARGS = (
    "--select-usb", "--video-source=camera", "--camera-facing=front",
    "--camera-size=1280x720", "--camera-fps=30",
    "--v4l2-sink=/dev/video42", "--no-video-playback", "--no-audio",
    "--no-window",
)
SETUP_ARGS = ("video_nr=42", "card_label=Live2D Phone Camera", "exclusive_caps=1")


def phone_supported():
    return is_linux() and fcntl is not None


def probe():
    """Query driver metadata only, never read frames or start streaming."""
    if not phone_supported():
        raise Problem("USB 手机桥接仅在 Linux 支持；请选择已安装的系统虚拟摄像头。")
    if not DEVICE.exists():
        return "missing"
    try:
        fd = os.open(DEVICE, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            raw = bytearray(104)
            fcntl.ioctl(fd, QUERYCAP, raw, True)
        finally:
            os.close(fd)
    except OSError as exc:
        raise Problem("无法查询 /dev/video42，请检查 video 设备访问权限。") from exc
    driver, name, _bus, _ver, caps, devcaps, *_ = struct.unpack("=16s32s32s6I", raw)
    if b"loopback" not in driver.lower() or name.split(b"\0")[0].decode(errors="replace") not in COMPATIBLE_CARDS:
        raise Problem("/dev/video42 不是本程序支持的虚拟摄像头；不会覆盖其他设备。")
    caps = devcaps if caps & CAP_DEVICE_CAPS else caps
    if caps & CAP_CAPTURE:
        return "capture"
    if caps & CAP_OUTPUT:
        return "output"
    raise Problem("Live2D Phone Camera 虚拟设备能力异常；请检查 v4l2loopback。")


class PhoneBridge(QObject):
    changed = Signal(str)
    available = Signal()
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.phase = "off"
        self.process = None
        self.deadline = 0.
        self.log = ""
        self.timer = QTimer(self)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.poll)

    @property
    def active(self):
        return self.phase != "off"

    @property
    def ready(self):
        return self.phase in ("ready", "external")

    def status(self, phase, message):
        self.phase = phase
        self.changed.emit(message)

    def start(self):
        if self.active:
            return
        if not phone_supported():
            self.fail("USB 手机桥接仅在 Linux 支持；请选择已安装的系统虚拟摄像头。")
            return
        try:
            scrcpy = shutil.which("scrcpy")
            if not scrcpy or not shutil.which("adb"):
                raise Problem("找不到 scrcpy 或 adb；请先安装这两个工具。")
            self.scrcpy = scrcpy
            state = probe()
            if state == "capture":
                # Never terminate or take ownership of an existing producer.
                self.status("external", "已接入现有 /dev/video42 视频流（外部进程，不由本程序关闭）")
                self.timer.start()
                self.available.emit()
                return
            if state == "missing":
                if Path("/sys/module/v4l2loopback").exists():
                    raise Problem("v4l2loopback 已加载，但没有 video42。请先建立 Live2D Phone Camera 虚拟设备；未改动其它设备。")
                pkexec, modprobe = shutil.which("pkexec"), shutil.which("modprobe")
                if not pkexec or not modprobe:
                    raise Problem("缺少 video42。请先运行 sudo modprobe v4l2loopback video_nr=42 card_label='Live2D Phone Camera' exclusive_caps=1。")
                # A user clicked the connection button; authorization remains
                # in the system's own polkit dialog (no captured passwords).
                self.status("init", "首次连接：请在系统授权弹窗中初始化虚拟摄像头。")
                self.launch(pkexec, (modprobe, "v4l2loopback", *SETUP_ARGS), 120.)
            else:
                self.start_scrcpy()
        except Problem as exc:
            self.fail(str(exc))

    def launch(self, program, args, timeout):
        self.log = ""
        proc = QProcess(self)
        self.process = proc
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._read_current)
        proc.finished.connect(self._finished_current)
        proc.errorOccurred.connect(self._error_current)
        self.deadline = monotonic() + timeout
        self.timer.start()
        proc.start(program, list(args))

    @Slot()
    def _read_current(self):
        if (proc := self.sender()) is self.process and proc is not None:
            self.read_log(proc)

    @Slot(int, QProcess.ExitStatus)
    def _finished_current(self, code, _status):
        proc = self.sender()
        if proc is not None:
            self.finished(proc, code)

    @Slot(QProcess.ProcessError)
    def _error_current(self, error):
        proc = self.sender()
        if proc is not None:
            self.process_error(proc, error)

    def _retire(self, proc):
        # Break signal connections before deferring QObject destruction.
        proc.readyReadStandardOutput.disconnect(self._read_current)
        proc.finished.disconnect(self._finished_current)
        proc.errorOccurred.disconnect(self._error_current)
        self.process = None
        proc.deleteLater()

    def start_scrcpy(self):
        self.status("starting", "正在通过 USB 启动手机前置摄像头…")
        self.launch(self.scrcpy, SCRCPY_ARGS, 25.)

    def read_log(self, proc):
        self.log = (self.log + bytes(proc.readAllStandardOutput()).decode(errors="replace"))[-2500:]

    def process_error(self, proc, error):
        if proc is self.process and error == QProcess.ProcessError.FailedToStart:
            self._retire(proc)
            self.fail("无法启动手机摄像头辅助程序，请检查安装和权限。")

    def finished(self, proc, code):
        if proc is not self.process:
            return
        self.read_log(proc)
        previous = self.phase
        self._retire(proc)
        if previous == "stopping":
            self.timer.stop()
            self.status("off", "手机摄像头已断开")
            return
        if previous == "init" and code == 0:
            try:
                state = probe()
                if state != "output":
                    raise Problem("虚拟设备未成功初始化；请检查 /dev/video42。")
                self.start_scrcpy()
            except Problem as exc:
                self.fail(str(exc))
            return
        error = next((line.strip() for line in reversed(self.log.splitlines()) if "ERROR" in line), "")
        if previous == "init":
            self.fail("虚拟摄像头初始化未完成（授权取消或驱动加载失败）。")
        elif previous == "ready":
            self.fail("手机摄像头连接已退出，请重新连接 USB。")
        else:
            self.fail("手机摄像头启动失败，请确认 USB 调试已授权并且只连接一部手机。" +
                      (" " + error[:180] if error else ""))

    def poll(self):
        if self.phase == "stopping":
            if self.process and monotonic() >= self.deadline:
                self.process.kill()
            return
        if self.phase in ("init", "starting") and monotonic() >= self.deadline:
            self.fail("手机连接等待超时，请确认 USB 调试授权后重试。")
            return
        if self.phase not in ("starting", "external", "ready"):
            return
        try:
            state = probe()
        except Problem as exc:
            self.fail(str(exc))
            return
        if self.phase == "starting" and state == "capture":
            self.status("ready", "已连接 Android 前置摄像头 · USB · 1280×720 / 30 FPS")
            self.available.emit()
        elif self.ready and state != "capture":
            self.fail("手机虚拟摄像头已失去视频流，请重新连接。")

    def stop(self):
        if not self.active or self.phase == "stopping":
            return
        if self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning:
            self.status("stopping", "正在断开手机摄像头…")
            self.deadline = monotonic() + 1.5
            self.process.terminate()
            self.timer.start()
        else:
            self.timer.stop()
            self.status("off", "手机摄像头已断开")

    def fail(self, message):
        self.stop()
        self.failed.emit(message)
        self.changed.emit(message)

    def close(self):
        self.stop()
        proc = self.process
        if proc is not None and proc.state() != QProcess.ProcessState.NotRunning:
            if not proc.waitForFinished(1600):
                proc.kill()
                proc.waitForFinished(1000)
        self.timer.stop()
