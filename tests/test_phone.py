"""Exercise ownership, cancellation and failure using fake USB subprocesses."""
import os
import struct
import tempfile
import unittest
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from facecapture.assets import Problem
from facecapture.phone import PhoneBridge, SCRCPY_ARGS, CAP_DEVICE_CAPS, probe, phone_supported
from tests.test_integration import mock_runtime
from facecapture.gui import Window


def synthetic_phone(pipe, device, task, rotation):
    assert device == 42
    while not pipe.poll():
        pipe.send((monotonic(), None))
        sleep(.02)


@unittest.skipUnless(phone_supported(), "Linux V4L2 / scrcpy bridge only")
class PhoneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["phone-test", "-platform", "offscreen"])

    def wait(self, predicate, timeout=4):
        end = monotonic() + timeout
        while monotonic() < end:
            self.app.processEvents()
            if predicate():
                return
            sleep(.01)
        self.fail("timed out")

    def test_query_metadata_no_read(self):
        for card in (b"Live2D Phone Camera", b"OnePlus Camera"):
            with self.subTest(card=card):
                def query(_fd, operation, raw, mutate):
                    self.assertEqual(operation, 0x80685600)
                    raw[:] = struct.pack("=16s32s32s6I", b"v4l2 loopback", card, b"platform", 1, CAP_DEVICE_CAPS, 2, 0, 0, 0)
                with patch("facecapture.phone.DEVICE") as dev, patch("facecapture.phone.os.open", return_value=7), \
                        patch("facecapture.phone.os.close") as close, patch("facecapture.phone.fcntl.ioctl", side_effect=query):
                    dev.exists.return_value = True
                    self.assertEqual(probe(), "output")
                    close.assert_called_once_with(7)

    def test_unrelated_loopback_or_camera_not_taken_over(self):
        for driver, card in ((b"v4l2 loopback", b"Other Camera"), (b"uvcvideo", b"Live2D Phone Camera")):
            with self.subTest(driver=driver, card=card):
                def query(_fd, operation, raw, mutate):
                    raw[:] = struct.pack("=16s32s32s6I", driver, card, b"platform", 1, CAP_DEVICE_CAPS, 2, 0, 0, 0)
                with patch("facecapture.phone.DEVICE") as dev, patch("facecapture.phone.os.open", return_value=7), \
                        patch("facecapture.phone.os.close"), patch("facecapture.phone.fcntl.ioctl", side_effect=query):
                    dev.exists.return_value = True
                    with self.assertRaises(Problem):
                        probe()

    def test_existing_external_stream_not_terminated(self):
        with patch("facecapture.phone.probe", return_value="capture"), patch("facecapture.phone.shutil.which", return_value="/bin/true"):
            bridge = PhoneBridge()
            ready = []
            bridge.available.connect(lambda: ready.append(1))
            bridge.start()
            self.assertEqual(bridge.phase, "external")
            self.assertEqual(ready, [1])
            self.assertIsNone(bridge.process)
            bridge.stop()
            self.assertFalse(bridge.active)

    def test_owned_process_only_starts_on_user_action_and_is_reaped(self):
        with tempfile.TemporaryDirectory() as tmp:
            program = Path(tmp) / "scrcpy"
            marker = Path(tmp) / "args"
            program.write_text("#!/usr/bin/env python3\nimport sys,time,pathlib\npathlib.Path(" + repr(str(marker)) + ").write_text('\\n'.join(sys.argv[1:]))\ntime.sleep(30)\n")
            program.chmod(0o755)
            with patch("facecapture.phone.probe", side_effect=lambda: "capture" if marker.exists() else "output"), \
                    patch("facecapture.phone.shutil.which", return_value=str(program)):
                bridge = PhoneBridge()
                ready, errors = [], []
                bridge.available.connect(lambda: ready.append(1))
                bridge.failed.connect(errors.append)
                self.assertFalse(marker.exists())
                try:
                    bridge.start()
                    self.wait(lambda: bridge.ready)
                    self.assertEqual(ready, [1])
                    self.assertEqual(marker.read_text().splitlines(), list(SCRCPY_ARGS))
                    self.assertIn("--select-usb", SCRCPY_ARGS)
                    self.assertIn("--no-audio", SCRCPY_ARGS)
                    self.assertIsNotNone(bridge.process)
                    bridge.stop()
                    self.wait(lambda: not bridge.active)
                    self.assertIsNone(bridge.process)
                    self.assertFalse(errors)
                finally:
                    bridge.close()

    def test_wrong_device_does_not_spawn(self):
        with patch("facecapture.phone.probe", side_effect=Problem("wrong device")), \
                patch("facecapture.phone.shutil.which", return_value="/bin/true"):
            bridge = PhoneBridge()
            errors = []
            bridge.failed.connect(errors.append)
            bridge.start()
            self.assertEqual(errors, ["wrong device"])
            self.assertIsNone(bridge.process)
            self.assertFalse(bridge.active)

    def test_missing_module_uses_interactive_system_authorization(self):
        with patch("facecapture.phone.probe", return_value="missing"), \
                patch("facecapture.phone.shutil.which", side_effect=lambda x: "/usr/bin/" + x), \
                patch("facecapture.phone.Path.exists", return_value=False), \
                patch.object(PhoneBridge, "launch") as launch:
            bridge = PhoneBridge()
            bridge.start()
            self.assertEqual(bridge.phase, "init")
            program, args, timeout = launch.call_args.args
            self.assertEqual(program, "/usr/bin/pkexec")
            self.assertEqual(args, ("/usr/bin/modprobe", "v4l2loopback", "video_nr=42", "card_label=Live2D Phone Camera", "exclusive_caps=1"))
            bridge.stop()

    def test_failed_process_does_not_leave_bridge_active(self):
        with patch("facecapture.phone.probe", return_value="output"), patch("facecapture.phone.shutil.which", return_value="/bin/false"):
            bridge = PhoneBridge()
            errors = []
            bridge.failed.connect(errors.append)
            try:
                bridge.start()
                self.wait(lambda: bool(errors))
                self.assertFalse(bridge.active)
                self.assertIsNone(bridge.process)
            finally:
                bridge.close()


    def test_real_window_connect_selects_42_and_disconnect_releases_capture(self):
        with mock_runtime() as model, patch("facecapture.phone.probe", return_value="capture"), \
                patch("facecapture.phone.shutil.which", return_value="/bin/true"), \
                patch("facecapture.gui.capture", synthetic_phone), \
                patch("facecapture.gui.device_ids", return_value=[0, 1]):
            window = Window(model, Path("unused"))
            try:
                window.show()
                self.wait(lambda: window.ready)
                self.assertIsNone(window.camera)
                self.assertFalse(window.phone.active)
                window.phone_button.click()
                self.wait(lambda: window.tracker.stamp is not None)
                self.assertEqual(window.devices.currentText(), "42")
                self.assertEqual(window.phone.phase, "external")
                self.assertIn("断开", window.phone_button.text())
                window.phone_button.click()
                self.wait(lambda: window.start.isEnabled())
                self.assertIsNone(window.camera)
                self.assertFalse(window.phone.active)
                self.assertEqual(window.phone_button.text(), "连接手机摄像头")
            finally:
                window.close()
                self.wait(lambda: not window.isVisible())
