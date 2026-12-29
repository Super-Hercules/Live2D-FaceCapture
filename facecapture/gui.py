"""Qt control desk. Native rendering and frame capture run in separate processes."""
from collections import deque
from pathlib import Path
from time import monotonic

from PySide6.QtCore import Qt, QTimer, QSignalBlocker
from PySide6.QtGui import QIcon, QImage, QIntValidator, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from .assets import Problem
from .camera_preferences import load_rotation, save_rotation
from .mapping import NEUTRAL, native_width
from .idle import IdleAnimator
from .idle_profile import load_profile, save_profile
from .idle_dialog import IdleDialog
from .parameter_locks import ConditionalLocks, load_rules, save_rules
from .lock_dialog import LockDialog
from .model_history import (choices, display_name, model_path, read_history, remember, write_history)
from .obs_source import ObsSource
from .phone import PhoneBridge, phone_supported
from .platform_support import camera_ids, camera_label
from .mouth_presets import POSES, pose
from .render import SIZE, missing_message
from .render_quality import OPTIONS, size_for, load_quality, save_quality
from .tracking import CALIBRATION_FRAMES, Tracker
from .widgets import Controls, Stage, STYLE, label, logo, panel, restyle
from .workers import ROTATIONS, RenderWorker, Worker, capture


def device_ids():
    """Enumerate names or candidate indices without opening a camera."""
    return camera_ids()


def fps(stamps, now):
    while stamps and stamps[0] < now - 1:
        stamps.popleft()
    if len(stamps) < 2 or stamps[-1] <= stamps[0]:
        return 0
    return round((len(stamps) - 1) / (stamps[-1] - stamps[0]))


def image_from(buffer, size=SIZE):
    w, h = size
    gl = QImage(memoryview(buffer).cast("B"), w, h, w * 4,
                QImage.Format.Format_RGBA8888_Premultiplied)
    # GL starts at the bottom. This also detaches the displayed frame before
    # the producer receives permission to write the shared buffer again.
    return gl.mirrored(False, True)


class Window(QWidget):
    def __init__(self, path, task, catalog=()):
        super().__init__()
        self.task = task
        self.recent_models = read_history()
        self.model_catalog = list(catalog)
        self.current_model = None
        self.render_quality = load_quality()
        self.setWindowTitle("Live2D · 本地面捕预览")
        self.resize(1140, 860)
        self.setMinimumSize(980, 670)
        self.render = self.camera = self.releasing = None
        self.obs_source = None
        self.phone = PhoneBridge(self)
        self.closing = False
        self.retiring = []
        self.ready = False
        self.specs = {}
        self.tracker = Tracker()
        self.idle = IdleAnimator()
        self.idle_profile = load_profile()
        self.lock_engine=ConditionalLocks()
        self.lock_rules=load_rules()
        self.lock_dialog=None
        self.lock_dirty=False
        self.lock_save=QTimer(self)
        self.lock_save.setSingleShot(True)
        self.lock_save.timeout.connect(self.save_locks)
        self.idle_dialog = None
        self.idle_dirty = False
        self.idle_save = QTimer(self)
        self.idle_save.setSingleShot(True)
        self.idle_save.timeout.connect(self.save_idle)
        self.detect_times, self.render_times = deque(), deque()
        self.last_draw = monotonic()
        self.last_stats = 0.
        self.layout_ui()
        self.phone.changed.connect(self.phone_changed)
        self.phone.available.connect(self.phone_available)
        self.phone.failed.connect(self.phone_failed)
        self.load(path)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)

    def layout_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 20)
        root.setSpacing(15)
        top = QHBoxLayout()
        top.setSpacing(14)
        icon = QLabel()
        icon.setPixmap(QPixmap.fromImage(logo()).scaled(
            34, 34, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.setWindowIcon(QIcon(icon.pixmap()))
        top.addWidget(icon)
        top.addWidget(label("面捕预览", "title"))
        top.addWidget(label("Live2D   /   本地运行"))
        top.addStretch()
        self.stats = label("检测 0 FPS     渲染 0 FPS")
        top.addWidget(self.stats)
        self.obs = Stage(obs=True)
        self.obs_button = QPushButton("OBS 角色窗口  ↗")
        self.obs_button.setToolTip("打开独立绿幕窗口，只绘制角色。再次点击可关闭。")
        self.obs_button.clicked.connect(self.toggle_obs)
        top.addWidget(self.obs_button)
        self.alpha_button = QPushButton("OBS 透明源")
        self.alpha_button.setToolTip("仅本机输出透明角色画面；OBS 添加浏览器源，不需要绿幕或屏幕采集。")
        self.alpha_button.clicked.connect(self.toggle_alpha)
        top.addWidget(self.alpha_button)
        root.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(14)
        preview, box = panel()
        row = QHBoxLayout()
        row.setSpacing(14)
        self.model_picker = QComboBox()
        self.model_picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.model_picker.setMinimumContentsLength(20)
        self.model_picker.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.model_picker.setToolTip("最近成功加载的模型和本地候选模型；切换模型会停止当前面捕。")
        self.model_picker.activated.connect(self.select_model)
        self.backend = label("")
        row.addWidget(self.model_picker, 1)
        row.addWidget(self.backend)
        select = QPushButton("打开其他模型")
        select.clicked.connect(self.choose)
        row.addWidget(select)
        box.addLayout(row)
        self.stage = Stage()
        self.stage.view_changed.connect(self.obs.set_view)
        self.obs.view_changed.connect(self.stage.set_view)
        box.addWidget(self.stage, 1)
        view_row = QHBoxLayout()
        view_row.addWidget(label("左键拖动 · 滚轮缩放 · 双击复位"))
        view_row.addStretch()
        self.quality_picker = QComboBox()
        for n in OPTIONS:
            self.quality_picker.addItem("自动清晰度" if n == 0 else f"{n} × {n}", n)
        self.quality_picker.setCurrentIndex(self.quality_picker.findData(self.render_quality))
        self.quality_picker.setToolTip("真实 OpenGL 渲染分辨率，自动：头 768 / 半身 1536 / 全身 2048。高分辨率需要更多 GPU 与 OBS 带宽。停止摄像头后可切换。")
        self.quality_picker.activated.connect(self.change_quality)
        view_row.addWidget(self.quality_picker)
        self.mouth_ref = QComboBox()
        self.mouth_ref.addItem("自然脸")
        self.mouth_ref.addItems(list(POSES))
        self.mouth_ref.setToolTip("停用摄像头时预览独立五元音参考口形；不代表自动语音识别。")
        view_row.addWidget(self.mouth_ref)
        self.idle_enabled = QCheckBox("自动待机")
        self.idle_enabled.setChecked(self.idle_profile.enabled)
        self.idle_enabled.toggled.connect(self.idle_toggled)
        self.idle_enabled.setToolTip("摄像头关闭或失去人脸后自然呼吸、眨眼和轻微活动；面捕恢复后平滑退出。")
        view_row.addWidget(self.idle_enabled)
        self.idle_settings = QPushButton("待机设置")
        self.idle_settings.setToolTip("自定义待机基准姿态、呼吸、眨眼和摆动；自动保存。")
        self.idle_settings.clicked.connect(self.open_idle_settings)
        view_row.addWidget(self.idle_settings)
        self.reset_view = QPushButton("复位视图")
        self.reset_view.clicked.connect(self.stage.reset_view)
        view_row.addWidget(self.reset_view)
        box.addLayout(view_row)
        self.idle_status = label("")
        box.addWidget(self.idle_status)
        self.alpha_status = label("")
        self.alpha_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.alpha_status.setWordWrap(True)
        box.addWidget(self.alpha_status)
        self.notice = label("")
        self.notice.setWordWrap(True)
        box.addWidget(self.notice)
        left.addWidget(preview, 1)

        capture_panel, box = panel()
        row = QHBoxLayout()
        self.state = label("摄像头已关闭", "heading")
        row.addWidget(self.state)
        row.addStretch()
        self.mirror = QCheckBox("镜像")
        self.mirror.setToolTip("反转水平转头、侧倾、水平视线，并交换左右眼眉")
        row.addWidget(label("画面旋转"))
        self.rotation = QComboBox()
        for angle in ROTATIONS:
            self.rotation.addItem(f"{angle}°", angle)
        self.rotation.setCurrentIndex(self.rotation.findData(load_rotation()))
        self.rotation.currentIndexChanged.connect(self.remember_rotation)
        self.rotation.setToolTip("将摄像头原始画面顺时针旋转；竖放笔记本可选 90° 或 270°。停止摄像头后可修改，选择自动保存。")
        row.addWidget(self.rotation)
        row.addWidget(self.mirror)
        box.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(label(camera_label()))
        self.devices = QComboBox()
        self.devices.setEditable(True)
        self.devices.setValidator(QIntValidator(0, 255, self.devices))
        self.devices.addItems([str(i) for i in device_ids()] or ["0"])
        self.devices.setToolTip("下拉选择设备或手动输入编号。只有点击启动才会打开设备。")
        self.devices.setMinimumWidth(90)
        row.addWidget(self.devices, 1)
        self.calibrate = QPushButton("自然脸校准")
        self.calibrate.clicked.connect(self.tracker_calibration)
        self.start = QPushButton("启动摄像头")
        self.start.clicked.connect(self.toggle_camera)
        row.addWidget(self.calibrate)
        row.addWidget(self.start)
        box.addLayout(row)
        row = QHBoxLayout()
        self.phone_button = QPushButton("连接手机摄像头")
        self.phone_button.setToolTip("通过 USB 启动 Android 前置摄像头并自动开始面捕，不采集音频。再次点击断开。")
        self.phone_button.clicked.connect(self.toggle_phone)
        if not phone_supported():
            self.phone_button.setEnabled(False)
            self.phone_button.setToolTip("此平台请通过已安装的系统虚拟摄像头手动接入手机画面。")
        row.addWidget(self.phone_button)
        self.phone_status = label("手机摄像头未连接" if phone_supported() else "USB 手机桥接仅支持 Linux；Windows 可手动选择系统虚拟摄像头。")
        self.phone_status.setWordWrap(True)
        row.addWidget(self.phone_status, 1)
        box.addLayout(row)
        row = QHBoxLayout()
        self.gaze_mode = QComboBox()
        self.gaze_mode.addItem("表情视线", "blend")
        self.gaze_mode.addItem("虹膜视线", "iris")
        self.gaze_mode.addItem("自适应视线", "auto")
        self.gaze_mode.setToolTip("仅切换垂直视线信号；停用摄像头后选择，再重新自然脸校准。")
        row.addWidget(self.gaze_mode)
        self.gaze_up = QPushButton("向上校准")
        self.gaze_down = QPushButton("向下校准")
        self.gaze_up.setToolTip("先自然脸校准；点击后保持头部不动，舒适地向上看直至完成。")
        self.gaze_down.setToolTip("先自然脸校准；点击后保持头部不动，舒适地向下看直至完成。")
        self.gaze_up.clicked.connect(lambda: self.tracker_gaze_calibration(1))
        self.gaze_down.clicked.connect(lambda: self.tracker_gaze_calibration(-1))
        self.gaze_up.setEnabled(False)
        self.gaze_down.setEnabled(False)
        row.addStretch()
        row.addWidget(self.gaze_up)
        row.addWidget(self.gaze_down)
        box.addLayout(row)
        self.hint = label("保持面对主屏的正常坐姿，放松面部后校准。")
        self.hint.setWordWrap(True)
        box.addWidget(self.hint)
        left.addWidget(capture_panel)
        body.addLayout(left, 1)
        self.controls = Controls()
        self.controls.lock_button.clicked.connect(self.open_locks)
        self.controls.frame.setFixedWidth(346)
        body.addWidget(self.controls.frame)
        root.addLayout(body, 1)

    def open_locks(self):
        if not self.ready:return
        if self.lock_dialog is None:
            self.lock_dialog=LockDialog(self.lock_rules,self.specs,self)
            self.lock_dialog.updated.connect(self.apply_locks)
        self.lock_dialog.show()
        self.lock_dialog.raise_()
        self.lock_dialog.activateWindow()

    def lock_button_text(self):
        n=sum(r.enabled and k in self.specs and r.source in self.specs for k,r in self.lock_rules.items())
        self.controls.lock_button.setText(f"参数固定 ({n})" if n else "参数固定")

    def apply_locks(self,rules):
        self.lock_rules=dict(rules)
        self.lock_dirty=True
        self.lock_save.start(250)
        self.lock_button_text()
        if self.lock_dialog:self.lock_dialog.feedback.setText("正在保存规则…")

    def save_locks(self):
        if not self.lock_dirty:return
        try:save_rules(self.lock_rules)
        except (OSError,ValueError):
            if self.lock_dialog:self.lock_dialog.feedback.setText("保存失败，请检查配置目录权限。")
            return
        self.lock_dirty=False
        if self.lock_dialog:self.lock_dialog.feedback.setText("已保存 · 下次启动直接恢复")

    def idle_toggled(self, checked):
        self.idle_profile.enabled = checked
        self.queue_idle_save()
        if self.idle_dialog:
            self.idle_dialog.sync(self.idle_profile)

    def queue_idle_save(self):
        self.idle_dirty = True
        self.idle_save.start(250)
        if self.idle_dialog:
            self.idle_dialog.feedback.setText("正在保存设置…")

    def save_idle(self):
        if not self.idle_dirty:
            return
        try:
            save_profile(self.idle_profile)
        except (OSError, ValueError) as exc:
            self.idle_status.setText("待机设置未能保存，请检查配置目录权限。")
            if self.idle_dialog:
                self.idle_dialog.feedback.setText("保存失败，请检查配置目录权限后重试。")
            return
        self.idle_dirty = False
        if self.idle_dialog:
            self.idle_dialog.feedback.setText("已保存 · 下次启动自动恢复")

    def apply_idle_profile(self, profile):
        self.idle_profile = profile
        self.idle_enabled.setChecked(profile.enabled)
        self.queue_idle_save()

    def preview_idle(self):
        if self.camera or self.phone.active or self.releasing:
            if self.idle_dialog:
                self.idle_dialog.feedback.setText("请先停止摄像头，再预览待机；不会中断当前面捕。")
            return
        self.mouth_ref.setCurrentIndex(0)
        self.idle_enabled.setChecked(True)
        if self.idle_dialog:
            self.idle_dialog.feedback.setText("正在预览待机姿态（主预览画面）")

    def open_idle_settings(self):
        if self.idle_dialog is None:
            self.idle_dialog = IdleDialog(self.idle_profile, self.specs, self)
            self.idle_dialog.updated.connect(self.apply_idle_profile)
            self.idle_dialog.preview_requested.connect(self.preview_idle)
        self.idle_dialog.sync(self.idle_profile)
        self.idle_dialog.show()
        self.idle_dialog.raise_()
        self.idle_dialog.activateWindow()

    def refresh_models(self):
        with QSignalBlocker(self.model_picker):
            self.model_picker.clear()
            for path, group in choices(self.recent_models, self.model_catalog, self.current_model):
                self.model_picker.addItem(f"{group} · {display_name(path)}", str(path))
                self.model_picker.setItemData(self.model_picker.count()-1, str(path),
                                             Qt.ItemDataRole.ToolTipRole)
            if not self.model_picker.count():
                self.model_picker.addItem("请选择本地模型", None)
            if self.current_model:
                index = self.model_picker.findData(str(self.current_model))
                if index >= 0:
                    self.model_picker.setCurrentIndex(index)

    def select_model(self, index):
        value = self.model_picker.itemData(index)
        if value:
            path = model_path(value)
            if path is not None and (path != self.current_model or not self.ready):
                self.load(path)

    def choose(self):
        directory = str(self.current_model.parent) if self.current_model else ""
        name, _ = QFileDialog.getOpenFileName(
            self, "打开角色", directory, "Live2D 模型 (*.model3.json)")
        if name:
            path = model_path(name)
            if path is not None:
                self.load(path)

    def retire(self, worker):
        if worker:
            worker.stop()
            self.retiring.append(worker)

    def unload(self, message):
        self.ready = False
        self.specs = {}
        self.quality_picker.setEnabled(False)
        self.idle_settings.setEnabled(False)
        self.controls.lock_button.setEnabled(False)
        self.lock_engine.reset()
        if self.lock_dialog:
            self.lock_dialog.close()
            self.lock_dialog.deleteLater()
            self.lock_dialog=None
        if self.idle_dialog:
            self.idle_dialog.close()
            self.idle_dialog.deleteLater()
            self.idle_dialog = None
        self.idle = IdleAnimator()
        self.idle_status.clear()
        self.stop_camera()
        self.retire(self.render)
        self.render = None
        self.obs.hide()
        self.obs.show_frame(QImage())
        self.obs_button.setEnabled(False)
        self.alpha_button.setEnabled(self.obs_source is not None)
        if self.obs_source:
            self.obs_source.publish(QImage())
        self.controls.reset({})
        self.backend.clear()
        self.render_times.clear()
        self.stage.show_frame(QImage(), "等待加载角色" if not message else "角色未加载")
        self.notice.setText(message)
        restyle(self.notice, "warning" if message else "muted")

    def change_quality(self, index):
        value = self.quality_picker.itemData(index)
        if self.camera or not self.ready or value == self.render_quality:
            with QSignalBlocker(self.quality_picker):
                self.quality_picker.setCurrentIndex(self.quality_picker.findData(self.render_quality))
            return
        try:
            save_quality(value)
        except (OSError, ValueError):
            self.notice.setText("无法保存渲染清晰度，但本次仍可使用。")
        self.render_quality = value
        # A quality change re-creates only the renderer. Preserve the viewport.
        zoom, pan = self.stage.zoom, self.stage.pan
        self.load(self.current_model)
        self.stage.change_view(zoom, pan)

    def load(self, path):
        self.unload("")
        self.stage.reset_view()
        self.mouth_ref.setCurrentIndex(0)
        self.current_model = model_path(path)
        self.refresh_models()
        if self.current_model is None or not self.current_model.is_file():
            self.unload("找不到模型文件。请打开本地 .model3.json 或使用 --model 指定。")
            return
        self.notice.setText("正在检查模型并初始化原生渲染…")
        try:
            self.render = RenderWorker(self.current_model, size_for(self.current_model,self.render_quality))
        except (OSError, RuntimeError):
            self.unload("无法创建渲染进程，请检查系统资源")

    def toggle_obs(self):
        if self.obs.isVisible():
            self.obs.hide()
        else:
            self.obs.show_frame(self.stage.image)
            self.obs.show()

    def toggle_alpha(self):
        if self.obs_source:
            self.stop_alpha()
            return
        if not self.ready:
            return
        try:
            self.obs_source=ObsSource()
        except OSError:
            self.alpha_status.setText("OBS 透明源启动失败：本机端口 18769 已被占用。")
            return
        self.obs_source.publish(self.stage.image)
        self.alpha_button.setText("关闭 OBS 透明源")
        self.refresh_alpha_status()

    def refresh_alpha_status(self):
        if self.obs_source and self.render:
            w,h=self.render.size
            self.alpha_status.setText(f"OBS 浏览器源：{self.obs_source.url}   ·   {w} × {h} · 最高 30 FPS")

    def stop_alpha(self):
        if self.obs_source:
            self.obs_source.close()
            self.obs_source=None
        self.alpha_button.setText("OBS 透明源")
        self.alpha_status.clear()

    def toggle_phone(self):
        if not phone_supported():
            return
        if self.phone.active:
            self.stop_camera()
        elif self.ready and not self.camera and not self.retiring:
            self.phone.start()

    def phone_changed(self, message):
        self.phone_status.setText(message)
        self.buttons(self.camera is not None)

    def phone_available(self):
        if not self.ready or self.closing or self.retiring or self.camera:
            self.phone.stop()
            return
        if self.devices.findText("42") < 0:
            self.devices.addItem("42")
        self.devices.setCurrentText("42")
        self.toggle_camera()

    def phone_failed(self, message):
        self.stop_camera(message)

    def buttons(self, active):
        pending = self.phone.active and not self.phone.ready
        self.phone_button.setText("断开手机摄像头" if self.phone.active else "连接手机摄像头")
        self.phone_button.setEnabled(phone_supported() and not self.closing and (self.phone.active or
                                         (self.ready and not active and not self.retiring)))
        self.quality_picker.setEnabled(self.ready and not active and not pending and not self.retiring)
        self.devices.setEnabled(not active and not pending)
        if active:
            self.mouth_ref.setCurrentIndex(0)
        self.mouth_ref.setEnabled(self.ready and not active and not self.retiring)
        self.rotation.setEnabled(not active and not pending and not self.retiring)
        self.gaze_mode.setEnabled(not active and not pending and not self.retiring)
        self.start.setText("停止摄像头" if active else "启动摄像头")
        restyle(self.start, "stop" if active else "start")
        self.start.setEnabled(active or (self.ready and not pending and not self.retiring))
        self.calibrate.setEnabled(False)
        self.gaze_up.setEnabled(False)
        self.gaze_down.setEnabled(False)
        if not active:
            self.gaze_up.setText("向上校准")
            self.gaze_down.setText("向下校准")

    def stop_camera(self, message=""):
        if self.camera:
            self.releasing = self.camera
        self.retire(self.camera)
        self.camera = None
        self.phone.stop()
        self.tracker = Tracker()
        self.detect_times.clear()
        self.buttons(False)
        self.state.setText("正在关闭摄像头…" if self.releasing else "摄像头已关闭")
        restyle(self.state, "heading")
        self.hint.setText(message or "保持面对主屏的正常坐姿，放松面部后校准。")
        restyle(self.hint, "warning" if message else "muted")

    def toggle_camera(self):
        if self.camera:
            self.stop_camera()
            return
        if not self.ready or self.retiring or (self.phone.active and not self.phone.ready):
            return
        text = self.devices.currentText()
        if len(text) > 3 or not text.isascii() or not text.isdecimal() or not 0 <= int(text) <= 255:
            self.stop_camera("请输入 0 至 255 的设备编号")
            return
        self.tracker.mapper.gaze_source = self.gaze_mode.currentData()
        try:
            self.camera = Worker(capture, int(text), self.task, self.rotation.currentData())
        except (OSError, RuntimeError):
            self.stop_camera("无法创建采集进程，请检查系统资源")
            return
        self.buttons(True)
        self.state.setText("正在启动…")
        self.hint.setText("正在加载本地检测器与设备…")
        restyle(self.hint, "muted")

    def remember_rotation(self, index):
        angle = self.rotation.itemData(index)
        if angle not in ROTATIONS:
            return
        try:
            save_rotation(angle)
        except (OSError, ValueError):
            self.hint.setText("本次旋转角度已更改，但无法保存下次启动设置。")
            restyle(self.hint, "warning")

    def tracker_calibration(self):
        self.tracker.calibrate()
        self.calibrate.setEnabled(False)
        self.gaze_up.setEnabled(False)
        self.gaze_down.setEnabled(False)

    def tracker_gaze_calibration(self, direction):
        if not self.camera or not self.tracker.calibrated or self.tracker.batch is not None:
            return
        self.tracker.calibrate_gaze(direction, monotonic())
        self.calibrate.setEnabled(False)
        self.gaze_up.setEnabled(False)
        self.gaze_down.setEnabled(False)
        name = "向上" if direction == 1 else "向下"
        self.hint.setText(f"请保持头部不动，{name}看，稍候开始采样。")

    def poll_camera(self, now):
        for _ in range(12):
            packet = self.camera.receive()
            if packet is None:
                break
            stamp, sample = packet
            self.tracker.feed(stamp, sample)
            self.detect_times.append(stamp)
        if self.tracker.stamp is None:
            return
        valid = self.tracker.current(now) is not None
        self.state.setText("●  跟踪中" if valid else "●  等待人脸")
        restyle(self.state, "active" if valid else "warning")
        batch = self.tracker.batch
        self.calibrate.setEnabled(valid and batch is None)
        gaze_enabled = valid and batch is None and self.tracker.calibrated
        for button, direction, name in ((self.gaze_up, 1, "向上"), (self.gaze_down, -1, "向下")):
            button.setEnabled(gaze_enabled)
            button.setText(name + "校准" + (" ✓" if direction in self.tracker.gaze_calibrated else ""))
        if not valid:
            hint = "未检测到人脸，角色将平滑进入待机或复位。请检查位置或画面旋转方向。"
        elif batch is not None:
            direction = self.tracker.gaze_direction
            if direction is None:
                hint = f"请保持自然表情…   {len(batch)} / {CALIBRATION_FRAMES}"
            else:
                name = "向上" if direction == 1 else "向下"
                hint = f"头部不动，保持舒适的{name}视线…   {len(batch)} / {CALIBRATION_FRAMES}"
        elif self.tracker.calibrated:
            hint = self.tracker.gaze_feedback or "已校准自然脸 · 可分别校准向上和向下视线"
            hint += " · 仅本次采集有效"
        else:
            hint = "保持面对主屏的自然坐姿，点击「自然脸校准」。"
        sample = self.tracker.current(now)
        if valid and self.tracker.calibrated:
            if self.tracker.mapper.gaze_available(sample):
                hint += " · " + self.tracker.mapper.gaze_readout(sample)
            else:
                hint += " · 暂无可靠虹膜信号"
        self.hint.setText(hint)

    def poll_render(self, now):
        packet = self.render.receive()
        if packet is None:
            return
        specs, backend, values = packet
        if specs is not None:
            self.ready = True
            self.specs = specs
            self.backend.setText(f"{backend} · {self.render.size[0]}p")
            self.refresh_alpha_status()
            self.controls.reset(specs)
            warning = missing_message(specs)
            text = warning or f"{len(specs)}/{len(NEUTRAL)} 项面部参数可用 · 悬停参数可查看原生范围"
            if self.current_model is not None:
                # Save only after the new native model actually rendered.
                self.recent_models = remember(self.current_model, self.recent_models)
                try:
                    write_history(self.recent_models)
                except (OSError, ValueError):
                    text += " · 最近模型记录保存失败"
                    warning = True
                self.refresh_models()
            self.notice.setText(text)
            restyle(self.notice, "warning" if warning else "muted")
            self.obs_button.setEnabled(True)
            self.alpha_button.setEnabled(True)
            self.idle_settings.setEnabled(True)
            self.controls.lock_button.setEnabled(True)
            self.lock_button_text()
            self.buttons(False)
        image = image_from(self.render.buffer,self.render.size)
        self.stage.show_frame(image)
        if self.obs_source:
            self.obs_source.publish(image)
        if self.obs.isVisible():
            self.obs.show_frame(image)
        self.render_times.append(now)
        self.controls.readback(values)
        self.tracker.mapper.settings = self.controls.settings(self.mirror.isChecked())
        targets = native_width(self.tracker.step(now), self.specs)
        reference = self.mouth_ref.currentText()
        manual = self.camera is None and reference in POSES
        face = self.tracker.current(now) is not None
        targets = self.lock_engine.apply(targets,now,self.lock_rules,self.specs,
                                         active=self.camera is not None,valid=face)
        if self.lock_dialog:
            self.lock_dialog.update_readout(self.lock_engine.readouts,self.lock_engine.raw,
                                            bool(self.camera and face))
        if manual:
            targets = pose(reference, self.specs)
        width = self.specs.get("ParamMouthWidth")
        targets = self.idle.step(targets, now, camera=self.camera is not None,
                                 face=face,
                                 enabled=self.idle_enabled.isChecked(), reference=manual,
                                 width_neutral=width.default if width else 0.,
                                 profile=self.idle_profile, specs=self.specs)
        state = ("参考口形" if manual else "待机中 · 呼吸 / 眨眼 / 轻微活动"
                 if self.idle.is_idle else "面捕驱动" if self.camera else "静止预览")
        if self.idle_status.text() != state:
            self.idle_status.setText(state)
        self.render.request(targets, now - self.last_draw)
        self.last_draw = now

    def tick(self):
        now = monotonic()
        if self.retiring:
            self.retiring = [w for w in self.retiring if not w.reap()]
            if self.releasing and self.releasing not in self.retiring:
                self.releasing = None
                self.state.setText("摄像头已关闭")
            if self.closing and not self.retiring and not self.phone.active:
                self.close()
                return
            if not self.retiring and not self.camera:
                self.buttons(False)
        if self.closing and not self.retiring and not self.phone.active:
            self.close()
            return
        if self.camera:
            try:
                self.poll_camera(now)
            except Problem as exc:
                self.stop_camera(str(exc))
        if self.render:
            try:
                self.poll_render(now)
            except Problem as exc:
                self.unload(str(exc))
        if now - self.last_stats > .35:
            tracking = fps(self.detect_times, now)
            rendering = fps(self.render_times, now)
            self.stats.setText(f"检测 {tracking} FPS     渲染 {rendering} FPS")
            self.last_stats = now

    def closeEvent(self, event):
        if not self.closing:
            self.closing = True
            self.setEnabled(False)
            self.idle_save.stop()
            self.save_idle()
            self.lock_save.stop()
            self.save_locks()
            self.obs.close()
            self.stop_alpha()
            self.unload("正在关闭…")
        if self.retiring or self.phone.active:
            event.ignore()  # keep processing events while native resources are released
            return
        self.timer.stop()
        super().closeEvent(event)


def run(path, task, catalog=()):
    app = QApplication(["Live2D FaceCapture"])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = Window(path, task, catalog)
    window.show()
    try:
        return app.exec()
    finally:
        window.stop_alpha()
        window.idle_save.stop()
        window.save_idle()
        window.lock_save.stop()
        window.save_locks()
        window.phone.close()
        # Also handle quit requests that bypass the window manager's close event.
        for worker in (window.camera, window.render, *window.retiring):
            if worker:
                worker.close()
