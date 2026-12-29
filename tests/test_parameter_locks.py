import json
import os
from pathlib import Path
import tempfile
from time import monotonic,sleep
import unittest
from unittest.mock import patch
from dataclasses import replace

from PySide6.QtWidgets import QApplication
from facecapture.parameter_locks import ConditionalLocks, LockRule, load_rules, save_rules
from facecapture.render import Parameter
from facecapture.mapping import NEUTRAL
from facecapture.gui import Window
from tests.test_integration import mock_runtime,synthetic_source

T="ParamMouthForm"
S="ParamMouthOpenY"
E="ParamEyeLOpen"
specs={T:Parameter(T,-1,0,1),S:Parameter(S,0,0,1),E:Parameter(E,0,1,1)}


class LockTests(unittest.TestCase):
    def rule(self,**kw):
        return replace(LockRule(True,.25,S,True,0.,.3,0.,.2,.4),**kw)

    def test_release_restore_smooth_and_rapid_reversal(self):
        e=ConditionalLocks();rules={T:self.rule()}
        def step(t,s,raw=.8):
            return e.apply({T:raw,S:s,E:1.},t,rules,specs)[T]
        self.assertEqual(step(0,.1),.8)
        self.assertAlmostEqual(step(.2,.1),.525)
        self.assertAlmostEqual(step(.4,.1),.25)
        self.assertEqual(e.readouts[T][-1],"固定")
        self.assertEqual(step(.5,.5),.25)
        self.assertAlmostEqual(step(.6,.5),.525)
        # The reversal begins with exactly the output previously delivered.
        self.assertAlmostEqual(step(.61,.1),.525)
        self.assertAlmostEqual(step(1.01,.1),.25)
        self.assertEqual(step(1.1,.9),.25)
        self.assertAlmostEqual(step(1.3,.9,.65),.65)
        self.assertEqual(e.readouts[T][-1],"跟随面捕")
        self.assertAlmostEqual(step(1.4,.9,.1),.1)
        self.assertAlmostEqual(step(1.5,.1,.1),.1)
        self.assertAlmostEqual(step(1.9,.1,.1),.25)

    def test_lower_bound_blink_and_hysteresis_at_native_max(self):
        e=ConditionalLocks()
        rules={E:LockRule(True,1.,E,True,.6,1.,.05,.1,.2)}
        def step(t,v):return e.apply({T:0.,S:0.,E:v},t,rules,specs)[E]
        step(0,.9);self.assertAlmostEqual(step(.3,.9),1.)
        self.assertAlmostEqual(step(.4,.1),1.)
        self.assertAlmostEqual(step(.51,.1),.1)
        # .62 is technically in range but inside the re-entry buffer.
        self.assertAlmostEqual(step(.6,.62),.62)
        self.assertAlmostEqual(step(.7,1.),.62)
        self.assertAlmostEqual(step(.91,1.),1.)
        self.assertEqual(e.readouts[E][-1],"固定")

    def test_two_rules_read_same_unmodified_input(self):
        e=ConditionalLocks()
        rules={T:self.rule(), S:LockRule(True,0.,S,False,0,1,0,.1,.1)}
        e.apply({T:.8,S:.8,E:1.},0,rules,specs)
        out=e.apply({T:.8,S:.8,E:1.},.5,rules,specs)
        self.assertEqual(out[S],0.)
        self.assertEqual(out[T],.8)  # condition sees .8, not the other rule's 0.
        self.assertEqual(e.readouts[T][1],.8)

    def test_disabled_lost_face_and_reset_do_not_snap(self):
        e=ConditionalLocks();rules={T:self.rule()}
        sample={T:.8,S:.1,E:1.}
        e.apply(sample,0,rules,specs)
        self.assertEqual(e.apply(sample,.5,rules,specs)[T],.25)
        self.assertEqual(e.apply(sample,.6,rules,specs,valid=False)[T],.25)
        self.assertAlmostEqual(e.apply(sample,.81,rules,specs,valid=False)[T],.8)
        e.apply(sample,.9,rules,specs)
        self.assertAlmostEqual(e.apply(sample,1.31,rules,specs)[T],.25)
        self.assertEqual(e.apply(sample,1.4,{},specs)[T],.25)
        self.assertAlmostEqual(e.apply(sample,1.6,{},specs)[T],.8)
        self.assertFalse(e.states)
        self.assertEqual(e.apply(sample,2.,rules,specs,active=False),sample)

    def test_saved_rules_and_validation(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/"locks.json"
            r={T:self.rule(hysteresis=.05)}
            save_rules(r,p);self.assertEqual(load_rules(p),r)
            p.write_text(json.dumps({"rules":{T:{"enabled":True,"source":[]},S:{"enabled":True,"source":S,"low":3,"high":1},E:{"enabled":True,"source":E,"value":99}}}))
            loaded=load_rules(p);self.assertEqual(set(loaded),{E})
            out=ConditionalLocks()
            out.apply({E:.4},0.,loaded,specs)
            self.assertEqual(out.apply({E:.4},1.,loaded,specs)[E],1.)
            save_rules({},p);self.assertEqual(load_rules(p),{})


class LockMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication(["locks","-platform","offscreen"])

    def wait(self,fn,w,timeout=8):
        end=monotonic()+timeout
        while monotonic()<end:
            self.app.processEvents()
            if fn():return
            sleep(.01)
        self.fail(w.hint.text()+" / "+w.notice.text())

    def test_menu_save_capture_and_idle_bypass(self):
        with tempfile.TemporaryDirectory() as temp,patch.dict(os.environ,XDG_CONFIG_HOME=temp),mock_runtime() as model, \
                patch("facecapture.gui.capture",synthetic_source),patch("facecapture.gui.device_ids",return_value=[7]):
            w=Window(model,Path("unused"))
            try:
                w.show();self.wait(lambda:w.ready,w)
                w.controls.lock_button.click();d=w.lock_dialog
                d.targets.setCurrentRow(d.keys.index(T))
                d.source.setCurrentIndex(d.source.findData(S))
                d.low.setValue(0);d.high.setValue(1)
                d.value.setValue(.25);d.enabled.setChecked(True)
                self.wait(lambda:not w.lock_dirty,w)
                self.assertEqual(load_rules()[T].source,S)
                self.assertEqual(w.controls.meters[T][1].value,0.)  # no camera: idle independent
                w.rotation.setCurrentIndex(w.rotation.findData(90))
                w.start.click()
                self.wait(lambda:w.tracker.current(monotonic()) is not None,w)
                self.wait(lambda:abs(w.controls.meters[T][1].value-.25)<.005,w)
                self.assertIn("固定",d.info.text())
                d.reset_all.click()
                self.wait(lambda:not w.lock_dirty,w)
                self.assertEqual(load_rules(),{})
                w.start.click();self.wait(lambda:w.camera is None and not w.retiring,w)
            finally:
                w.close(); self.wait(lambda:not w.isVisible(),w)
