"""Platform decisions are tested without opening a real camera or Windows GUI."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import main
from facecapture import platform_support
from facecapture.assets import Problem, driver, inspect_model
from facecapture.phone import phone_supported, probe
from facecapture.workers import camera_backends, open_camera
from tests.test_render import fake_model


@patch("facecapture.platform_support.platform_name", new=lambda: "win32")
class WindowsPlatformTests(unittest.TestCase):
    def test_direct_main_gui_without_unix_display(self):
        with patch.dict(os.environ, DISPLAY="", WAYLAND_DISPLAY="", QT_QPA_PLATFORM="offscreen"), patch("sys.argv", ["main.py"]), \
                patch("facecapture.model_history.read_history", return_value=[]), \
                patch("facecapture.gui.run", return_value=0) as run:
            self.assertTrue(platform_support.graphical_session())
            self.assertEqual(main.main(), 0)
            run.assert_called_once()

    def test_windows_default_render_and_reject_linux_egl(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(driver(), "pygame")
        with patch.dict(os.environ, LIVE2D_GL="egl"):
            with self.assertRaisesRegex(Problem, "Windows"):
                driver()

    def test_windows_camera_index_candidates_do_not_probe(self):
        with patch("facecapture.platform_support.Path.glob") as glob:
            self.assertEqual(platform_support.camera_ids(), [0, 1, 2, 3])
            self.assertEqual(platform_support.camera_name(2), "摄像头 2")
            glob.assert_not_called()

    def test_msmf_then_dshow_releases_failed_handle(self):
        first, second = Mock(), Mock()
        first.isOpened.return_value = False
        second.isOpened.return_value = True
        cv = SimpleNamespace(CAP_MSMF=1400, CAP_DSHOW=700,
                             VideoCapture=Mock(side_effect=[first, second]))
        with patch.dict(os.environ, {}, clear=True):
            self.assertIs(open_camera(cv, 3, lambda: False), second)
        self.assertEqual([c.args for c in cv.VideoCapture.call_args_list], [(3, 1400), (3, 700)])
        first.release.assert_called_once()
        second.release.assert_not_called()

    def test_backend_override_and_cancellation(self):
        cv = SimpleNamespace(CAP_MSMF=1400, CAP_DSHOW=700, VideoCapture=Mock())
        with patch.dict(os.environ, LIVE2D_CAMERA_BACKEND="dshow"):
            self.assertEqual(camera_backends(cv), (700,))
        with patch.dict(os.environ, LIVE2D_CAMERA_BACKEND="msmf"):
            self.assertEqual(camera_backends(cv), (1400,))
        with patch.dict(os.environ, LIVE2D_CAMERA_BACKEND="invalid"):
            with self.assertRaises(Problem):
                camera_backends(cv)
        cv.VideoCapture.return_value.isOpened.return_value = False
        with patch.dict(os.environ, LIVE2D_CAMERA_BACKEND="auto"):
            self.assertIsNone(open_camera(cv, 0, lambda: True))
        cv.VideoCapture.assert_called_once_with(0, 1400)
        cv.VideoCapture.return_value.release.assert_called_once()

    def test_windows_appdata_and_xdg_override(self):
        with patch.dict(os.environ, {"LOCALAPPDATA": "/tmp/localapp"}, clear=True):
            self.assertEqual(platform_support.configuration_root(), Path("/tmp/localapp"))
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/override", "LOCALAPPDATA": "/tmp/localapp"}, clear=True):
            self.assertEqual(platform_support.configuration_root(), Path("/tmp/override"))

    def test_linux_phone_bridge_disabled_on_windows(self):
        with patch("facecapture.phone.DEVICE") as device:
            self.assertFalse(phone_supported())
            with self.assertRaisesRegex(Problem, "Linux"):
                probe()
            device.exists.assert_not_called()

    def test_windows_model_reference_separators_and_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = fake_model(root)
            (root / "Textures").mkdir()
            (root / "Textures" / "tex.png").write_bytes(b"texture")
            data = json.loads(model.read_text())
            for value in ("Textures/tex.png", r"Textures\tex.png"):
                data["FileReferences"]["Textures"] = [value]
                model.write_text(json.dumps(data))
                self.assertEqual(inspect_model(model), (True, None))
            for value in (r"..\outside.png", r"C:\temp\tex.png", r"\\server\tex.png", "/private.png"):
                data["FileReferences"]["Textures"] = [value]
                model.write_text(json.dumps(data))
                with self.assertRaises(Problem):
                    inspect_model(model)


@patch("facecapture.platform_support.platform_name", new=lambda: "linux")
class LinuxPlatformTests(unittest.TestCase):
    def test_linux_display_guard_and_camera_backend(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(platform_support.graphical_session())
            self.assertEqual(platform_support.camera_name(42), "/dev/video42")
            self.assertEqual(camera_backends(SimpleNamespace(CAP_V4L2=200)), (200,))
        with patch.dict(os.environ, WAYLAND_DISPLAY="wayland-1"):
            self.assertTrue(platform_support.graphical_session())


if __name__ == "__main__":
    unittest.main()
