from math import isclose
import unittest

from facecapture.idle import FADE, LOSS_DELAY, SECONDARY, IdleAnimator, standby
from facecapture.mapping import NEUTRAL


class IdleTests(unittest.TestCase):
    def test_natural_idle(self):
        frames = [standby(i/120) for i in range(19*120)]
        self.assertEqual(min(p["ParamEyeLOpen"] for p in frames), 0.)
        self.assertEqual(max(p["ParamEyeLOpen"] for p in frames), 1.)
        self.assertGreater(max(p["ParamBreath"] for p in frames), .64)
        for p in frames:
            self.assertLessEqual(abs(p["ParamAngleX"]), 3.)
            self.assertEqual(p["ParamEyeLOpen"], p["ParamEyeROpen"])
            self.assertEqual(p["ParamMouthOpenY"], 0.)
            self.assertEqual(p["ParamMouthForm"], 0.)
        self.assertLess(max(abs(b["ParamEyeLOpen"]-a["ParamEyeLOpen"])
                            for a,b in zip(frames,frames[1:])), .16)

    def test_live_dropout_and_smooth_recovery(self):
        a = IdleAnimator()
        talking = dict(NEUTRAL, ParamAngleX=7., ParamEyeBallY=.72,
                       ParamMouthOpenY=.65, ParamEyeROpen=.15)
        def step(t, face, live=talking):
            return a.step(live,t,camera=True,face=face)
        frame = step(0.,True)
        self.assertEqual({k:frame[k] for k in NEUTRAL},talking)
        self.assertFalse(a.is_idle)
        step(LOSS_DELAY-.01,False)
        self.assertFalse(a.is_idle)
        first = step(LOSS_DELAY+.01,False)
        self.assertTrue(a.is_idle)
        self.assertEqual(first,frame)
        idle = step(2.4,False)
        self.assertEqual(idle["ParamMouthOpenY"],0.)
        resumed = step(2.41,True)
        self.assertEqual(resumed,idle)
        for t in (2.5,2.6,2.7):
            mid=step(t,True)
            self.assertGreater(mid["ParamMouthOpenY"],0.)
            self.assertLess(mid["ParamMouthOpenY"],.65)
        settled = step(2.41+FADE+.01,True)
        self.assertEqual({k:settled[k] for k in NEUTRAL},talking)
        self.assertTrue(all(settled[k]==0. for k in SECONDARY))

    def test_off_switch_manual_pose_and_native_width(self):
        a = IdleAnimator()
        frame=a.step(dict(NEUTRAL,ParamMouthWidth=.8),0.,camera=False,face=False,width_neutral=.2)
        self.assertTrue(a.is_idle)
        self.assertEqual(frame["ParamMouthWidth"],.2)
        active=a.step(NEUTRAL,2.,camera=False,face=False)
        first=a.step(NEUTRAL,2.1,camera=False,face=False,enabled=False)
        self.assertEqual(first,active)
        self.assertFalse(a.is_idle)
        self.assertEqual(a.step(NEUTRAL,3.,camera=False,face=False,enabled=False),
                         dict(NEUTRAL,**dict.fromkeys(SECONDARY,0.)))
        ref=dict(NEUTRAL,ParamMouthOpenY=.96,ParamMouthWidth=.56)
        out=a.step(ref,3.1,camera=False,face=False,reference=True)
        self.assertEqual({k:out[k] for k in NEUTRAL},ref)
        self.assertFalse(a.is_idle)
