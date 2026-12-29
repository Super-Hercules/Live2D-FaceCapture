"""Qt presentation. The OBS surface deliberately has no controls or overlays."""
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from math import exp, log

from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider,
    QVBoxLayout, QWidget,
)

from .mapping import Settings

STYLE = """
QWidget { background: #12151c; color: #ecf0f5; font: 14px "Noto Sans CJK SC"; }
QLabel, QCheckBox, QSlider { background: transparent; }
QFrame#panel { background: #1b202a; border: 1px solid #2c3440; border-radius: 12px; }
QFrame#rule { background: #303742; max-height: 1px; min-height: 1px; }
QLabel#title { font-size: 21px; font-weight: 700; }
QLabel#heading { font-size: 15px; font-weight: 600; }
QLabel#muted { color: #a5afc1; font-size: 13px; }
QLabel#numbers { color: #ccd8e5; font: 13px "DejaVu Sans Mono"; }
QLabel#active { color: #67e6c5; }
QLabel#warning { color: #ffc988; font-size: 13px; }
QPushButton, QComboBox { background: #282f3c; border: 1px solid #394353;
                         border-radius: 7px; padding: 7px 14px; }
QPushButton:hover, QComboBox:hover { background: #343e4e; border-color: #617389; }
QPushButton:focus, QComboBox:focus { border-color: #77cfbe; }
QPushButton#start { background: #68e3c3; color: #09281f; border-color: #68e3c3; font-weight: 600; }
QPushButton#start:hover { background: #88f3d8; }
QPushButton#stop { background: #512f38; color: #ffb8bb; border-color: #83505b; }
QPushButton:disabled, QPushButton#start:disabled, QComboBox:disabled, QCheckBox:disabled {
    color: #858e9e; background: #222834; border-color: #2a313e; }
QComboBox QLineEdit { background: #282f3c; border: none; }
QSlider::groove:horizontal { background: #394252; height: 4px; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #5cc6b4; border-radius: 2px; }
QSlider::handle:horizontal { background: #b8f6e4; border-radius: 6px; width: 12px; margin: -4px 0; }
QToolTip { color: #edf6f8; background: #2e3847; border: 1px solid #56647c; padding: 6px; }
"""


def label(text, style="muted"):
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setObjectName(style)
    return item


def restyle(widget, style):
    if widget.objectName() != style:
        widget.setObjectName(style)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()


def panel():
    frame = QFrame()
    frame.setObjectName("panel")
    box = QVBoxLayout(frame)
    box.setContentsMargins(20, 16, 20, 16)
    box.setSpacing(10)
    return frame, box


def rule():
    line = QFrame()
    line.setObjectName("rule")
    return line


def draw_mark(p, center, size):
    p.save()
    p.translate(center)
    p.scale(size / 32, size / 32)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor("#66ddc0"), 2.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    for x, height in ((-6, 3), (0, 8), (6, 5)):
        p.drawLine(x, -height, x, height)
    for _ in range(4):
        p.drawLine(-14, -9, -14, -14)
        p.drawLine(-14, -14, -9, -14)
        p.rotate(90)
    p.restore()


def logo():
    image = QImage(64, 64, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    draw_mark(p, QPoint(32, 32), 58)
    p.end()
    return image


class Stage(QWidget):
    view_changed = Signal(float, QPointF)

    def __init__(self, obs=False):
        super().__init__()
        self.obs = obs
        self.image = QImage()
        self.message = ""
        self.zoom = 1.
        self.pan = QPointF()
        self._drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip("左键拖动模型 · 滚轮以指针为中心缩放 · 双击复位")
        self.setMinimumSize(240, 240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        if obs:
            self.setWindowTitle("Live2D · OBS")
            self.resize(640, 640)

    def show_frame(self, image, message=""):
        self.image = image
        self.message = message
        self.update()

    def base_size(self):
        return max(1, min(self.width(), self.height()))

    def view_rect(self):
        size = self.base_size() * self.zoom
        center = QRectF(self.rect()).center() + self.pan * self.base_size()
        return QRectF(center.x() - size / 2, center.y() - size / 2, size, size)

    def set_view(self, zoom, pan):
        self.zoom = zoom
        self.pan = QPointF(pan)
        self.update()

    def change_view(self, zoom, pan):
        self.set_view(zoom, pan)
        self.view_changed.emit(self.zoom, self.pan)

    def reset_view(self):
        self.change_view(1., QPointF())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.image.isNull():
            self._drag = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.position() - self._drag
            self._drag = event.position()
            self.change_view(self.zoom, self.pan + delta / self.base_size())
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._drag is not None:
            self._drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.reset_view()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        if self.image.isNull():
            event.ignore()
            return
        steps = event.angleDelta().y() / 120
        if not steps:
            steps = event.pixelDelta().y() / 60
        if not steps:
            event.ignore()
            return
        zoom = exp(max(log(.25), min(log(5.), log(self.zoom) + steps * log(1.15))))
        anchor = (event.position() - QRectF(self.rect()).center()) / self.base_size()
        # Keep the same model point below the mouse while changing its scale.
        pan = anchor + (self.pan - anchor) * (zoom / self.zoom)
        self.change_view(zoom, pan)
        event.accept()

    def paintEvent(self, event):
        p = QPainter(self)
        area = self.rect()
        if self.obs:
            p.fillRect(area, QColor("#00ff00"))
        else:
            p.fillRect(area, QColor("#141923"))
            p.setPen(QPen(QColor("#2c3443"), 1.5))
            for x in range(12, self.width(), 24):
                for y in range(12, self.height(), 24):
                    p.drawPoint(x, y)
        if not self.image.isNull():
            dest = self.view_rect()
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(dest, self.image)
        elif not self.obs:
            draw_mark(p, area.center() - QPoint(0, 20), 46)
            p.setPen(QColor("#b6c2d3"))
            p.drawText(area.translated(0, 32), Qt.AlignmentFlag.AlignCenter, self.message)
        p.end()


class Meter(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(85, 14)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.spec = self.value = None

    def paintEvent(self, event):
        p = QPainter(self)
        bar = QRect(0, self.height() // 2 - 2, self.width(), 5)
        p.fillRect(bar, QColor("#343e4c"))
        spec = self.spec
        if spec and self.value is not None and spec.high > spec.low:
            def x(value):
                return round((spec.clamp(value) - spec.low) / (spec.high - spec.low) * self.width())

            a, b = sorted((x(0), x(self.value)))
            p.fillRect(a, bar.top(), b - a, bar.height(), QColor("#68e3c3"))
            if spec.low < 0 < spec.high:
                p.fillRect(x(0), bar.top() - 2, 1, 9, QColor("#9baebf"))
        p.end()


NAMES = {
    "AngleX": "左右转头", "AngleY": "抬头低头", "AngleZ": "侧倾",
    "EyeLOpen": "左眼开合", "EyeROpen": "右眼开合", "EyeBallX": "水平视线",
    "EyeBallY": "垂直视线", "BrowLY": "左眉", "BrowRY": "右眉",
    "MouthOpenY": "开口", "MouthForm": "嘴角", "MouthWidth": "口宽",
    "MouthRound": "圆唇", "JawOpen": "下颌",
    "LipUpper": "上唇", "LipLower": "下唇",
    "MouthCornerL": "左嘴角", "MouthCornerR": "右嘴角", "MouthPucker": "嘟嘴收口",
}


class Controls:
    def __init__(self):
        self.frame, box = panel()
        header = QHBoxLayout()
        header.addWidget(label("面部参数", "heading"))
        header.addStretch()
        self.lock_button=QPushButton("参数固定")
        self.lock_button.setToolTip("配置固定值、触发参数、范围和释放/恢复时间")
        self.lock_button.setEnabled(False)
        header.addWidget(self.lock_button)
        header.addWidget(label("原生读回"))
        box.addLayout(header)
        self.meters = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(3)
        for i, (name, title) in enumerate(NAMES.items()):
            caption, bar, num = label(title, ""), Meter(), label("—", "numbers")
            num.setMinimumWidth(52)
            num.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row = i + (i >= 3) + (i >= 9)
            if i in (3, 9):
                grid.setRowMinimumHeight(row - 1, 6)
            for col, item in enumerate((caption, bar, num)):
                grid.addWidget(item, row, col)
            self.meters["Param" + name] = caption, bar, num
        box.addLayout(grid, 1)
        box.addWidget(rule())
        box.addWidget(label("头部灵敏度", "heading"))
        self.axes = []
        axes = QGridLayout()
        axes.setHorizontalSpacing(12)
        for i, gain in enumerate(Settings().gains):
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, 200)
            slider.setValue(round(gain * 100))
            value = label(f"{gain:.2f}", "numbers")
            slider.valueChanged.connect(lambda n, v=value: v.setText(f"{n / 100:.2f}"))
            invert = QCheckBox("反向")
            for col, item in enumerate((label("XYZ"[i]), slider, value, invert)):
                axes.addWidget(item, i, col)
            self.axes.append((slider, invert))
        box.addLayout(axes)
        self.reset({})

    def settings(self, mirror):
        return Settings(mirror, tuple(s.value() / 100 for s, _ in self.axes),
                        tuple(c.isChecked() for _, c in self.axes))

    def reset(self, specs):
        for key, (caption, bar, num) in self.meters.items():
            spec = specs.get(key)
            bar.spec, bar.value = spec, None
            tip = (f"{spec.name}   {spec.low:g} ～ {spec.high:g}   默认 {spec.default:g}"
                   if spec else key)
            for widget in (caption, bar, num):
                widget.setToolTip(tip)
            num.setText("缺少" if specs and not spec else "—")
            restyle(num, "warning" if specs and not spec else "numbers")
            bar.update()

    def readback(self, values):
        for key, value in values.items():
            _, bar, num = self.meters[key]
            bar.value = value
            bar.update()
            num.setText(f"{value:.2f}" if abs(value) >= .005 else "0.00")
