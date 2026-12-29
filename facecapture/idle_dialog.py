"""Nonmodal live standby editor; changes take effect only during standby."""
from PySide6.QtCore import Qt, QSignalBlocker, Signal
from PySide6.QtWidgets import (QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget)

from .idle_profile import IdleProfile, MOTION_FIELDS
from .mapping import NEUTRAL
from .widgets import NAMES, label


class IdleDialog(QDialog):
    updated = Signal(object)
    preview_requested = Signal()

    def __init__(self, profile, specs, parent=None):
        super().__init__(parent)
        self.setWindowTitle("自定义待机")
        self.resize(520, 610)
        self.setMinimumSize(440, 475)
        self.setModal(False)
        self.profile, self.specs = profile, specs
        self.pose_boxes, self.motion_boxes = {}, {}
        box = QVBoxLayout(self)
        box.addWidget(label("待机姿态与动作", "title"))
        hint = label("待机时实时生效；正常面捕不受影响。设置自动保存，重开软件恢复。")
        hint.setWordWrap(True)
        box.addWidget(hint)
        tabs = QTabWidget()
        box.addWidget(tabs, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(14, 12, 14, 12)
        form.setVerticalSpacing(9)
        for key in NEUTRAL:
            if key not in specs:
                continue
            spec = specs[key]
            widget = self.spin(spec.low, spec.high, .5 if spec.high-spec.low > 4 else .05, "")
            widget.setToolTip(key + " · 原生参数范围")
            form.addRow(NAMES.get(key.removeprefix("Param"), key), widget)
            self.pose_boxes[key] = widget
            widget.valueChanged.connect(lambda value, k=key: self.change_pose(k, value))
        scroll.setWidget(page)
        tabs.addTab(scroll, "基准姿态")
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(14, 16, 14, 16)
        form.setVerticalSpacing(14)
        for key, (title, low, high, _default, step, suffix) in MOTION_FIELDS.items():
            widget = self.spin(low, high, step, suffix)
            widget.valueChanged.connect(lambda value, k=key: self.change_motion(k, value))
            self.motion_boxes[key] = widget
            form.addRow(title, widget)
        hint = label("动作幅度或眨眼频率设为 0 即禁用对应动作。")
        hint.setWordWrap(True)
        form.addRow(hint)
        tabs.addTab(page, "动态效果")
        self.feedback = label("已读取上次待机设置")
        self.feedback.setWordWrap(True)
        box.addWidget(self.feedback)
        row = QHBoxLayout()
        self.reset = QPushButton("一键恢复默认")
        self.reset.clicked.connect(self.reset_all)
        row.addWidget(self.reset)
        row.addStretch()
        preview = QPushButton("预览待机")
        preview.clicked.connect(self.preview_requested.emit)
        row.addWidget(preview)
        done = QPushButton("完成")
        done.clicked.connect(self.close)
        row.addWidget(done)
        box.addLayout(row)
        self.sync(profile)

    @staticmethod
    def spin(low, high, step, suffix):
        widget = QDoubleSpinBox()
        widget.setDecimals(3)
        widget.setRange(low, high)
        widget.setSingleStep(step)
        widget.setSuffix(suffix)
        widget.setKeyboardTracking(False)
        widget.setMinimumWidth(110)
        return widget

    def sync(self, profile):
        self.profile = profile
        for key, widget in self.pose_boxes.items():
            spec = self.specs[key]
            default = spec.default if key == "ParamMouthWidth" else NEUTRAL[key]
            with QSignalBlocker(widget):
                widget.setValue(spec.clamp(profile.pose.get(key, default)))
        for key, widget in self.motion_boxes.items():
            with QSignalBlocker(widget):
                widget.setValue(getattr(profile, key))

    def change_pose(self, key, value):
        self.profile.pose[key] = value
        self.updated.emit(self.profile)

    def change_motion(self, key, value):
        setattr(self.profile, key, value)
        self.updated.emit(self.profile)

    def reset_all(self):
        self.sync(IdleProfile())
        self.updated.emit(self.profile)
