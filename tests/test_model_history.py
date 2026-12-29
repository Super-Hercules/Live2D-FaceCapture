import json
import os
from pathlib import Path
import tempfile
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from facecapture.gui import Window
from facecapture.model_history import (choices, display_name, history_path, read_history,
                                       remember, startup_model, write_history)
from tests.test_integration import mock_runtime
from tests.test_render import fake_model


class HistoryTests(unittest.TestCase):
    def test_last_valid_model_and_explicit_override(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_CONFIG_HOME=tmp):
            a_dir = Path(tmp)/"a"; a_dir.mkdir()
            b_dir = Path(tmp)/"b"; b_dir.mkdir()
            a,b = fake_model(a_dir),fake_model(b_dir)
            missing = Path(tmp)/"missing.model3.json"
            write_history([missing,b,a,b])
            self.assertEqual(read_history(),[missing,b.resolve(),a.resolve()])
            self.assertEqual(startup_model(None,a), b.resolve())
            self.assertEqual(startup_model(a,b),a.absolute())
            b.unlink()
            self.assertEqual(startup_model(None,b),a.resolve())
            a.unlink()
            self.assertEqual(startup_model(None,b),b.absolute())

    def test_mru_dedup_catalog_and_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            a_dir = Path(tmp)/"a"; a_dir.mkdir()
            b_dir = Path(tmp)/"b"; b_dir.mkdir()
            a,b = fake_model(a_dir),fake_model(b_dir)
            self.assertEqual(remember(a,[b,a]),[a.resolve(),b.resolve()])
            self.assertEqual(choices([b],[a,b]),[(b.resolve(),"最近"),(a.resolve(),"本地")])
            self.assertEqual("Avatar · v04 · portrait",display_name(Path("/x/Avatar/v04/runtime/portrait.model3.json")))

    def test_corrupt_history_and_missing_references(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,XDG_CONFIG_HOME=tmp):
            path=history_path();path.parent.mkdir(parents=True)
            path.write_text("broken")
            self.assertEqual(read_history(),[])
            a_dir=Path(tmp)/"a";a_dir.mkdir();a=fake_model(a_dir)
            bad=Path(tmp)/"bad.model3.json";bad.write_text('{"Version":3,"FileReferences":{}}')
            write_history([bad,a])
            self.assertEqual(startup_model(None,bad),a.resolve())


class HistoryGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication(["history", "-platform","offscreen"])

    def wait(self, fn, w, timeout=8):
        end=monotonic()+timeout
        while monotonic()<end:
            self.app.processEvents()
            if fn():return
            sleep(.01)
        self.fail(w.notice.text())

    def test_model_list_switch_reopen_and_failure_does_not_replace_history(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,XDG_CONFIG_HOME=tmp),mock_runtime() as a:
            b_dir=Path(tmp)/"b";b_dir.mkdir();b=fake_model(b_dir)
            w=Window(a,Path("unused"),catalog=[a,b])
            try:
                w.show(); self.wait(lambda:w.ready,w)
                self.assertEqual(read_history(),[a.resolve()])
                self.assertEqual(w.model_picker.count(),2)
                index=w.model_picker.findData(str(b.resolve()))
                self.assertGreaterEqual(index,0)
                w.model_picker.activated.emit(index)
                self.wait(lambda:w.ready and w.current_model==b.resolve(),w)
                self.assertEqual(read_history(),[b.resolve(),a.resolve()])
                self.assertEqual(w.model_picker.currentData(),str(b.resolve()))
                bad=Path(tmp)/"failed.model3.json";bad.write_text("{}")
                w.load(bad)
                self.wait(lambda:w.render is None,w)
                self.assertEqual(read_history()[0],b.resolve())
            finally:
                w.close();self.wait(lambda:not w.isVisible(),w)
            w2=Window(startup_model(None,a),Path("unused"),catalog=[a,b])
            try:
                w2.show();self.wait(lambda:w2.ready,w2)
                self.assertEqual(w2.current_model,b.resolve())
                self.assertEqual(w2.model_picker.currentData(),str(b.resolve()))
                self.assertIsNone(w2.camera)
            finally:
                w2.close();self.wait(lambda:not w2.isVisible(),w2)
