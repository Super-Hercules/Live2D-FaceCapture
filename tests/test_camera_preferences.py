from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
from facecapture.camera_preferences import load_rotation,save_rotation,ROTATIONS
from tests.test_integration import mock_runtime, QApplication
from facecapture.gui import Window

class CameraPreferenceTests(unittest.TestCase):
    def test_rotation_settings(self):
        with TemporaryDirectory() as t:
            p=Path(t)/"camera.json"
            self.assertEqual(load_rotation(p),0)
            for angle in ROTATIONS:
                save_rotation(angle,p)
                self.assertEqual(load_rotation(p),angle)
            for invalid in (45,-90,360,True,"90"):
                with self.assertRaises(ValueError):
                    save_rotation(invalid,p)
            self.assertEqual(load_rotation(p),270)
            p.write_text('{"rotation":"90"}')
            self.assertEqual(load_rotation(p),0)

    @unittest.skipIf(QApplication is None,"需要 PySide6")
    def test_rotation_restored_with_new_window(self):
        app=QApplication.instance() or QApplication(["rotation","-platform","offscreen"])
        with TemporaryDirectory() as t, patch.dict("os.environ",XDG_CONFIG_HOME=t), mock_runtime() as model:
            w=Window(model,Path("unused"))
            self.assertEqual(w.rotation.currentData(),0)
            w.rotation.setCurrentIndex(w.rotation.findData(270))
            self.assertEqual(load_rotation(),270)
            w.close()
            end=__import__("time").monotonic()+10
            while w.retiring and __import__("time").monotonic()<end:
                app.processEvents();__import__("time").sleep(.01)
            w2=Window(model,Path("unused"))
            self.assertEqual(w2.rotation.currentData(),270)
            self.assertIsNone(w2.camera)
            w2.close()
            end=__import__("time").monotonic()+10
            while w2.retiring and __import__("time").monotonic()<end:
                app.processEvents();__import__("time").sleep(.01)
