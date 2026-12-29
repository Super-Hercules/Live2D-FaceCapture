import json
import os
from pathlib import Path
import tempfile
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from facecapture.idle import IdleAnimator, standby
from facecapture.idle_profile import IdleProfile, config_path, load_profile, save_profile
from facecapture.mapping import NEUTRAL
from facecapture.render import Parameter
from facecapture.gui import Window
from tests.test_integration import mock_runtime


class IdleProfileTests(unittest.TestCase):
    def test_persist_roundtrip_and_factory_reset(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_CONFIG_HOME=tmp):
            profile = IdleProfile(enabled=False, pose={"ParamMouthForm": .7, "ParamAngleX": 3.5},
                                  blink_rate=0., breath_period=6.2)
            save_profile(profile)
            self.assertEqual(load_profile(), profile)
            self.assertEqual(config_path().parent, Path(tmp)/"live2d-facecapture")
            self.assertTrue(config_path().exists())
            self.assertEqual(list(config_path().parent.glob(".idle-*")), [])
            save_profile(IdleProfile())
            self.assertEqual(load_profile(), IdleProfile())

    def test_invalid_and_unrecognized_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"profile.json"
            p.write_text("{bad")
            self.assertEqual(load_profile(p), IdleProfile())
            p.write_text(json.dumps({"enabled": "yes", "head_sway": 20, "blink_rate": -3,
                                     "breath_period": 0, "motion_speed": "fast",
                                     "pose": {"ParamAngleX": 4, "ParamMouthForm": float("nan"),
                                              "ParamUnknown": 100}}))
            q = load_profile(p)
            self.assertTrue(q.enabled)
            self.assertEqual(q.head_sway, 2.)
            self.assertEqual(q.blink_rate, 0.)
            self.assertEqual(q.breath_period, 2.)
            self.assertEqual(q.motion_speed, 1.)
            self.assertEqual(q.pose, {"ParamAngleX":4.})

    def test_static_custom_pose_and_native_limits(self):
        p = IdleProfile(pose={"ParamAngleX": 20., "ParamMouthWidth": .75,
                              "ParamMouthForm": .6, "ParamEyeLOpen": .5},
                        head_sway=0, body_sway=0, gaze_sway=0, breath_strength=0, blink_rate=0)
        specs = {"ParamAngleX": Parameter("ParamAngleX", -10, 0, 10),
                 "ParamMouthWidth": Parameter("ParamMouthWidth", 0, 0, .5)}
        frames = [standby(t, p, .2, specs) for t in (0., 2.51, 10., 45.)]
        self.assertTrue(all(f == frames[0] for f in frames))
        self.assertEqual(frames[0]["ParamAngleX"], 10.)
        self.assertEqual(frames[0]["ParamMouthWidth"], .5)
        self.assertEqual(frames[0]["ParamMouthForm"], .6)
        self.assertEqual(frames[0]["ParamEyeLOpen"], .5)
        self.assertEqual(standby(0, IdleProfile(), .2)["ParamMouthWidth"], .2)

    def test_custom_pose_does_not_override_face_or_reference(self):
        a = IdleAnimator()
        p = IdleProfile(pose={"ParamAngleX": 5., "ParamMouthForm": 1.})
        out = a.step(NEUTRAL,0.,camera=False,face=False,profile=p)
        self.assertEqual(out["ParamMouthForm"], 1.)
        live = dict(NEUTRAL, ParamMouthOpenY=.6)
        a.step(live, 1., camera=True, face=True, profile=p)
        out = a.step(live, 2., camera=True,face=True, profile=p)
        self.assertEqual({k:out[k] for k in NEUTRAL}, live)
        ref = dict(NEUTRAL, ParamMouthWidth=.6)
        out = a.step(ref,3.,camera=False,face=False,reference=True,profile=p)
        self.assertEqual({k:out[k] for k in NEUTRAL},ref)


class IdleMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["idle-menu", "-platform", "offscreen"])

    def wait(self, predicate, timeout=8):
        end = monotonic()+timeout
        while monotonic()<end:
            self.app.processEvents()
            if predicate():
                return
            sleep(.01)
        self.fail("timed out")

    def test_window_menu_live_preview_restart_and_reset(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,XDG_CONFIG_HOME=tmp), mock_runtime() as model:
            w = Window(model, Path("unused"))
            try:
                w.show(); self.wait(lambda:w.ready)
                w.idle_settings.click()
                menu = w.idle_dialog
                self.assertTrue(menu.isVisible())
                self.assertEqual(set(menu.pose_boxes),set(w.specs))
                menu.pose_boxes["ParamMouthForm"].setValue(.7)
                menu.motion_boxes["head_sway"].setValue(0.)
                menu.pose_boxes["ParamAngleX"].setValue(3.)
                self.wait(lambda:w.controls.meters["ParamMouthForm"][1].value is not None and
                          abs(w.controls.meters["ParamMouthForm"][1].value-.7)<.001)
                self.wait(lambda:config_path().exists() and not w.idle_dirty)
                self.assertEqual(load_profile().pose["ParamAngleX"],3.)
                w.idle_enabled.setChecked(False)
                # Immediate close must flush instead of losing the debounce.
            finally:
                w.close(); self.wait(lambda:not w.isVisible())
            self.assertFalse(load_profile().enabled)
            w2 = Window(model,Path("unused"))
            try:
                w2.show(); self.wait(lambda:w2.ready)
                self.assertFalse(w2.idle_enabled.isChecked())
                w2.idle_settings.click()
                self.assertEqual(w2.idle_dialog.pose_boxes["ParamMouthForm"].value(),.7)
                w2.idle_dialog.preview_requested.emit()
                self.assertTrue(w2.idle_enabled.isChecked())
                self.wait(lambda:abs(w2.controls.meters["ParamMouthForm"][1].value-.7)<.001)
                w2.idle_dialog.reset.click()
                self.wait(lambda:w2.controls.meters["ParamMouthForm"][1].value==0.)
                self.wait(lambda:not w2.idle_dirty)
                self.assertEqual(load_profile(),IdleProfile())
            finally:
                w2.close();self.wait(lambda:not w2.isVisible())
