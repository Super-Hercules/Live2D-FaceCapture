"""Real IPC + software EGL + Qt. The detector and live2d module are test doubles."""
from contextlib import contextmanager, closing
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from facecapture.assets import ROOT
from facecapture.detector import features
from facecapture.mapping import NEUTRAL
from facecapture.platform_support import is_windows
from facecapture.workers import RenderWorker
from tests.test_detector import result_for
from tests.test_render import fake_model

try:
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from facecapture.gui import Window, STYLE
except ImportError:
    QApplication = None


@contextmanager
def mock_runtime():
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LIVE2D_RUNTIME=tmp,
                                                          LIVE2D_GL="pygame" if is_windows() else "egl", LIBGL_ALWAYS_SOFTWARE="1"):
        (Path(tmp) / "live2d.py").write_text("from tests.gl_double import *\n")
        yield fake_model(tmp)


def synthetic_source(pipe, device, task, rotation=0):
    assert device == 7 and rotation == 90
    result = result_for(yaw=16, eyeBlinkLeft=1., mouthSmileLeft=.7, jawOpen=.6,
                        mouthUpperUpLeft=.8, mouthUpperUpRight=.7, mouthLowerDownRight=.65)
    while not pipe.poll():
        pipe.send((monotonic(), features(result, 640, 480)))
        sleep(.02)


def stalled_source(pipe, device, task, rotation=0):
    pipe.send((monotonic(), None))
    sleep(30)  # simulate a driver that never returns from read()


class IntegrationTests(unittest.TestCase):
    def test_check_cli_relative_path_no_camera(self):
        with mock_runtime() as model:
            result = subprocess.run([sys.executable, "-B", ROOT / "main.py", "--check", "--model", model.name],
                                    cwd=model.parent, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("19/19", result.stdout)
        self.assertIn("参数与画面均发生变化", result.stdout)

    def test_shared_pixels_and_readback(self):
        with mock_runtime() as model, closing(RenderWorker(model)) as worker:
            specs, backend, values = worker.receive(15)
            self.assertIn("原生物理", backend)
            self.assertEqual(set(specs), set(NEUTRAL))
            self.assertEqual(values, NEUTRAL)
            self.assertEqual(worker.buffer[:4], [255, 0, 0, 255])
            self.assertEqual(worker.buffer[-4:], [0, 0, 0, 0])
            worker.request(dict(NEUTRAL, ParamEyeLOpen=0, ParamMouthOpenY=1), .033)
            specs, _, values = worker.receive(5)
            self.assertIsNone(specs)
            self.assertEqual(values["ParamMouthOpenY"], 1)
            self.assertEqual(worker.buffer[:4], [0, 0, 255, 255])


@unittest.skipIf(QApplication is None, "需要 PySide6 离屏平台")
class QtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(STYLE)

    def wait_for(self, condition, window, timeout=10):
        end = monotonic() + timeout
        while not condition():
            self.app.processEvents()
            if monotonic() >= end:
                self.fail(window.notice.text() + " / " + window.hint.text())
            sleep(.005)

    def test_no_model(self):
        with patch("facecapture.gui.Worker") as capture_worker, \
                patch("facecapture.gui.RenderWorker") as render_worker:
            window = Window(Path("absent.model3.json"), Path("unused"))
            try:
                window.show()
                self.app.processEvents()
                self.assertFalse(window.start.isEnabled())
                self.assertIn("找不到模型", window.notice.text())
                capture_worker.assert_not_called()
                render_worker.assert_not_called()
            finally:
                window.close()

    def test_drag_zoom_reset_sync_to_obs(self):
        with mock_runtime() as model:
            window = Window(model, Path("unused"))
            try:
                window.show()
                self.wait_for(lambda: window.ready, window)
                stage = window.stage
                original = stage.view_rect()
                position = QPoint(stage.width() // 2 + 28, stage.height() // 2 - 20)
                QTest.mousePress(stage, Qt.MouseButton.LeftButton, pos=position)
                QTest.mouseMove(stage, position + QPoint(45, 30))
                QTest.mouseRelease(stage, Qt.MouseButton.LeftButton, pos=position + QPoint(45, 30))
                shifted = stage.view_rect()
                self.assertAlmostEqual(shifted.x() - original.x(), 45, places=5)
                self.assertAlmostEqual(shifted.y() - original.y(), 30, places=5)
                self.assertEqual(window.obs.pan, stage.pan)
                pos = QPointF(position)
                uv = ((pos.x() - shifted.x()) / shifted.width(),
                      (pos.y() - shifted.y()) / shifted.height())
                def wheel(delta):
                    event = QWheelEvent(pos, QPointF(stage.mapToGlobal(position)), QPoint(),
                                        QPoint(0, delta), Qt.MouseButton.NoButton,
                                        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
                    QApplication.sendEvent(stage, event)
                    self.assertTrue(event.isAccepted())
                wheel(120)
                self.assertAlmostEqual(stage.zoom, 1.15)
                zoomed = stage.view_rect()
                self.assertAlmostEqual((pos.x() - zoomed.x()) / zoomed.width(), uv[0])
                self.assertAlmostEqual((pos.y() - zoomed.y()) / zoomed.height(), uv[1])
                window.obs_button.click()
                self.app.processEvents()
                self.assertEqual(stage.pan, window.obs.pan)
                self.assertEqual(stage.zoom, window.obs.zoom)
                self.assertEqual(window.obs.image, stage.image)
                wheel(12000)
                self.assertAlmostEqual(stage.zoom, 5.)
                wheel(-12000)
                self.assertAlmostEqual(stage.zoom, .25)
                window.reset_view.click()
                self.assertEqual(stage.view_rect(), original)
                self.assertEqual(window.obs.pan, QPointF())
                self.assertEqual(window.obs.zoom, 1.)
                wheel(120)
                QTest.mouseDClick(window.obs, Qt.MouseButton.LeftButton,
                                  pos=QPoint(window.obs.width() // 2, window.obs.height() // 2))
                self.assertEqual(stage.zoom, 1.)
                self.assertEqual(stage.pan, QPointF())
                self.assertIsNone(window.camera)
            finally:
                window.close()
                self.wait_for(lambda: not window.isVisible(), window)

    def test_stalled_capture_does_not_block_render_or_exit(self):
        with mock_runtime() as model, patch("facecapture.gui.capture", stalled_source):
            window = Window(model, Path("unused"))
            try:
                window.show()
                self.wait_for(lambda: window.ready, window)
                window.start.click()
                self.wait_for(lambda: window.tracker.stamp is not None, window)
                window.start.click()
                self.assertIn("正在关闭", window.state.text())
                self.assertFalse(window.start.isEnabled())
                last = window.last_draw
                self.wait_for(lambda: window.last_draw > last, window)
                self.wait_for(lambda: window.start.isEnabled(), window, timeout=4)
                self.assertIn("已关闭", window.state.text())
            finally:
                window.close()
                self.wait_for(lambda: not window.isVisible(), window)

    def test_gui_egl_synthetic_capture_obs_calibration_and_stop(self):
        with mock_runtime() as model, patch("facecapture.gui.capture", synthetic_source), \
                patch("facecapture.gui.device_ids", return_value=[7]):
            window = Window(model, Path("unused"))
            try:
                window.show()
                self.wait_for(lambda: window.ready, window)
                self.assertIsNone(window.camera)
                self.assertFalse(window.obs.isVisible())
                self.assertEqual(window.stage.image.pixelColor(10, 740).getRgb(), (255, 0, 0, 255))
                self.assertEqual(window.stage.image.pixelColor(10, 10).alpha(), 0)
                window.obs_button.click()
                self.app.processEvents()
                self.assertTrue(window.obs.isVisible())
                shot = window.obs.grab().toImage()
                self.assertEqual(shot.pixelColor(10, 10).getRgb(), (0, 255, 0, 255))
                self.assertEqual(shot.pixelColor(10, shot.height() - 10).red(), 255)
                self.assertEqual(window.rotation.count(), 4)
                window.mouth_ref.setCurrentIndex(1)
                mouth = window.controls.meters["ParamMouthOpenY"][1]
                upper = window.controls.meters["ParamLipUpper"][1]
                self.wait_for(lambda: mouth.value is not None and abs(mouth.value-.96)<.001 and upper.value>.8, window)
                window.rotation.setCurrentIndex(window.rotation.findData(90))
                window.start.click()
                self.assertIsNotNone(window.camera)
                self.assertFalse(window.rotation.isEnabled())
                self.assertFalse(window.mouth_ref.isEnabled())
                self.assertEqual(window.mouth_ref.currentIndex(),0)
                left = window.controls.meters["ParamEyeLOpen"][1]
                right = window.controls.meters["ParamEyeROpen"][1]
                self.wait_for(lambda: left.value < .05 and window.calibrate.isEnabled(), window)
                self.assertEqual(right.value, 1)
                self.wait_for(lambda: upper.value>.9 and window.controls.meters["ParamMouthCornerL"][1].value>.9, window)
                self.assertAlmostEqual(window.controls.meters["ParamMouthCornerR"][1].value,0.)
                self.assertLess(window.obs.image.pixelColor(10, 740).red(), 20)
                window.mirror.click()
                self.wait_for(lambda: right.value < .05 and left.value > .95, window)
                window.calibrate.click()
                self.wait_for(lambda: window.tracker.calibrated and right.value > .95, window)
                self.assertTrue(window.gaze_up.isEnabled())
                self.assertTrue(window.gaze_down.isEnabled())
                window.gaze_up.click()
                self.assertEqual(window.tracker.gaze_direction, 1)
                self.assertFalse(window.gaze_down.isEnabled())
                window.start.click()
                self.wait_for(lambda: not window.retiring, window)
                self.assertIsNone(window.camera)
                self.assertFalse(window.tracker.calibrated)
                self.assertTrue(window.rotation.isEnabled())
                self.assertTrue(window.mouth_ref.isEnabled())
                self.assertTrue(window.start.isEnabled())
                self.assertFalse(window.calibrate.isEnabled())
                self.assertFalse(window.gaze_up.isEnabled())
                self.assertFalse(window.gaze_down.isEnabled())
                window.obs_button.click()
                self.assertFalse(window.obs.isVisible())
            finally:
                window.close()
                self.wait_for(lambda: not window.isVisible(), window)
                self.assertFalse(window.retiring)
