from dataclasses import replace
from unittest import TestCase

from facecapture.mapping import Mapper, NEUTRAL, Settings, native_width
from facecapture.sample import Sample


def settled(sample, config=Settings()):
    mapper = Mapper(config)
    for i in range(90):
        values = mapper.step(sample, i / 60)
    return values


class MappingTests(TestCase):
    def test_native_width_neutral_and_live_expansion(self):
        from types import SimpleNamespace as Spec
        key = "ParamMouthWidth"
        for default in (-1., 0., .25):
            specs={key: Spec(low=-1., default=default, high=1.)}
            self.assertEqual(native_width(NEUTRAL,specs)[key], default)
            self.assertEqual(native_width({**NEUTRAL,key:1.},specs)[key], 1.)
            self.assertEqual(native_width({**NEUTRAL,key:-1.},specs)[key], -1.)
            self.assertAlmostEqual(native_width({**NEUTRAL,key:.5},specs)[key], (default+1)/2)
        self.assertEqual(NEUTRAL[key],0.)
        self.assertEqual(native_width(NEUTRAL,{}), NEUTRAL)

    def test_rebased_reference_width(self):
        from types import SimpleNamespace as Spec
        from facecapture.mouth_presets import POSES, pose
        key = "ParamMouthWidth"
        old = {key: Spec(low=-1., default=-1., high=1.)}
        new = {key: Spec(low=0., default=0., high=1.)}
        for name in POSES:
            a, b = pose(name, old), pose(name, new)
            self.assertAlmostEqual(b[key], (a[key]+1)/2)
            self.assertEqual({**a,key:b[key]},b)
        self.assertEqual(native_width(NEUTRAL,new)[key],0.)
        self.assertEqual(native_width({**NEUTRAL,key:1.},new)[key],1.)

    def test_neutral_and_noise(self):
        self.assertEqual(len(NEUTRAL), 19)
        self.assertEqual(settled(Sample()), NEUTRAL)
        self.assertEqual(settled(Sample(yaw=.6, roll=-.1, smile=-.01, opening=.01,
                                        gaze_y=.02, jaw=.03, width=.69)), NEUTRAL)

    def test_calibration_uses_per_feature_median(self):
        mapper = Mapper()
        baseline = Sample(yaw=-8, pitch=5, roll=6, blink_l=.15, blink_r=.12,
                          gaze_x=.15, gaze_y=-.1, brow_l=.12, brow_r=-.15,
                          smile=.17, opening=.07, width=.78, roundness=.09, jaw=.15)
        mapper.calibrate([baseline, Sample(yaw=50, blink_l=.9), baseline])
        self.assertEqual(mapper.step(baseline, 0), NEUTRAL)
        mapper.settings = Settings(mirror=True)
        values = mapper.step(replace(baseline, blink_l=1), .03)
        self.assertEqual(values["ParamEyeLOpen"], 1)
        self.assertLess(values["ParamEyeROpen"], .3)
        with self.assertRaises(ValueError):
            mapper.calibrate([])
        with self.assertRaises(ValueError):
            mapper.calibrate([Sample(jaw=float("inf"))])

    def test_independent_blinks_and_mouth_features(self):
        for sample, changed, target in (
            (Sample(blink_l=.95), "ParamEyeLOpen", 0),
            (Sample(blink_r=.95), "ParamEyeROpen", 0),
            (Sample(opening=.45), "ParamMouthOpenY", 1),
            (Sample(smile=.9), "ParamMouthForm", 1),
            (Sample(smile=-.8), "ParamMouthForm", -1),
            (Sample(width=.9), "ParamMouthWidth", 1),
            (Sample(width=.45), "ParamMouthWidth", -1),
            (Sample(roundness=.85), "ParamMouthRound", 1),
            (Sample(jaw=.9), "ParamJawOpen", 1),
            (Sample(pucker=.9), "ParamMouthPucker", 1),
        ):
            with self.subTest(sample=sample):
                values = settled(sample)
                self.assertAlmostEqual(values[changed], target)
                self.assertEqual({**values, changed: NEUTRAL[changed]}, NEUTRAL)

    def test_lips_asymmetry_and_neutral_calibration(self):
        sample = Sample(lip_upper=.52, lip_lower=-.52, smile_l=.85, smile_r=.2)
        v = settled(sample)
        self.assertAlmostEqual(v["ParamLipUpper"], 1.)
        self.assertAlmostEqual(v["ParamLipLower"], -1.)
        self.assertAlmostEqual(v["ParamMouthCornerL"], 1.)
        self.assertAlmostEqual(v["ParamMouthCornerR"], 0.)
        m = settled(sample, Settings(mirror=True))
        self.assertAlmostEqual(m["ParamMouthCornerR"], 1.)
        self.assertAlmostEqual(m["ParamMouthCornerL"], 0.)
        self.assertEqual(m["ParamLipUpper"], v["ParamLipUpper"])
        symmetric = settled(Sample(smile=.7, smile_l=.7, smile_r=.7))
        self.assertGreater(symmetric["ParamMouthForm"], .9)
        self.assertEqual(symmetric["ParamMouthCornerL"], 0.)
        self.assertEqual(symmetric["ParamMouthCornerR"], 0.)
        mapper = Mapper()
        mapper.calibrate([sample]*15)
        self.assertEqual(mapper.step(sample,0), NEUTRAL)

    def test_asymmetric_vertical_gaze_calibration(self):
        mapper = Mapper()
        baseline = Sample(gaze_y=.08)
        mapper.calibrate([baseline]*15)
        up = replace(baseline, gaze_y=.25)
        down = replace(baseline, gaze_y=-.54)
        self.assertAlmostEqual(mapper.calibrate_gaze_y(1,[up]*15), .17)
        self.assertAlmostEqual(mapper.calibrate_gaze_y(-1,[down]*15), .62)
        for sample, value in ((baseline,0.),(up,1.),(down,-1.),
                              (replace(baseline,gaze_y=.95),1.),
                              (replace(baseline,gaze_y=-.9),-1.)):
            targets = mapper._targets(sample)
            self.assertAlmostEqual(targets["ParamEyeBallY"],value)
            self.assertEqual({**targets,"ParamEyeBallY":0.},NEUTRAL)
        self.assertAlmostEqual(mapper._targets(replace(baseline,gaze_y=.1875))["ParamEyeBallY"],.5)
        original=mapper.gaze_y_spans.copy()
        for bad in (baseline, down, Sample(gaze_y=float("nan"))):
            with self.assertRaises(ValueError):
                mapper.calibrate_gaze_y(1,[bad]*15)
        self.assertEqual(mapper.gaze_y_spans,original)
        mapper.calibrate([baseline]*15)
        self.assertEqual(mapper.gaze_y_spans,{-1:.8,1:.8})

    def test_iris_source_and_small_reliable_calibration(self):
        mapper=Mapper()
        mapper.gaze_source="iris"
        base=Sample(gaze_y=.9,iris_gaze_y=.02,iris_valid=1.)
        mapper.calibrate([base]*15)
        up=replace(base,iris_gaze_y=.08)
        self.assertAlmostEqual(mapper.calibrate_gaze_y(1,[up]*15),.06)
        self.assertAlmostEqual(mapper._targets(up)["ParamEyeBallY"],1.)
        self.assertEqual(mapper._targets(base)["ParamEyeBallY"],0.)
        self.assertEqual(mapper._targets(replace(up,iris_valid=0.))["ParamEyeBallY"],0.)
        with self.assertRaises(ValueError):
            mapper.calibrate_gaze_y(1,[replace(base,iris_gaze_y=.025)]*15)

    def test_auto_directional_signal_selection(self):
        mapper=Mapper()
        mapper.gaze_source="auto"
        base=Sample(iris_valid=1.,iris_r_valid=1.,lid_r_valid=1.,iris_l_valid=1.)
        mapper.calibrate([base]*15)
        self.assertEqual(mapper._targets(base)["ParamEyeBallY"],0.)
        up=replace(base,iris_gaze_y=.006,iris_r_y=.005,iris_l_y=.009,lid_r_y=.25,gaze_y=.02)
        down=replace(base,iris_gaze_y=-.43,iris_r_y=-.2,lid_r_y=-.08,gaze_y=-.1)
        mapper.calibrate_gaze_y(1,[up]*15)
        mapper.calibrate_gaze_y(-1,[down]*15)
        self.assertEqual(mapper.auto_sources,{1:"lid_r_y",-1:"iris_gaze_y"})
        self.assertAlmostEqual(mapper._targets(up)["ParamEyeBallY"],1.)
        self.assertAlmostEqual(mapper._targets(down)["ParamEyeBallY"],-1.)
        self.assertEqual(mapper._targets(base)["ParamEyeBallY"],0.)
        with self.assertRaises(ValueError):
            mapper.calibrate_gaze_y(1,[replace(base,lid_r_y=.006)]*15)
        with self.assertRaises(ValueError):
            mapper.calibrate_gaze_y(1,[replace(up,pitch=7)]*15)
        self.assertEqual(mapper.auto_sources[1],"lid_r_y")
        mapper.calibrate([base]*15)
        self.assertEqual(mapper.auto_sources,{-1:None,1:None})

    def test_auto_weak_or_noisy_rejected(self):
        mapper=Mapper()
        mapper.gaze_source="auto"
        b=Sample(iris_valid=1.,lid_r_valid=1.)
        mapper.calibrate([replace(b,lid_r_y=(i-7)*.012) for i in range(15)])
        with self.assertRaises(ValueError):
            mapper.calibrate_gaze_y(1,[replace(b,lid_r_y=.09) for i in range(15)])
        self.assertEqual(mapper.auto_sources[1],None)

    def test_speech_follows_aperture_without_using_jaw(self):
        mapper = Mapper()
        first, second, third = [
            mapper.step(Sample(opening=opening), i * .04)["ParamMouthOpenY"]
            for i, opening in enumerate((.18, .36, .0))
        ]
        self.assertLess(0, first)
        self.assertLess(first, second)
        self.assertLess(third, second)

    def test_head_gains_mirror_gaze_and_brows(self):
        sample = Sample(yaw=8, pitch=-8, roll=9, gaze_x=.45, gaze_y=.3, brow_l=.6, brow_r=-.45)
        original = settled(sample)
        mirror = settled(sample, Settings(mirror=True))
        for key in ("ParamAngleX", "ParamAngleZ", "ParamEyeBallX"):
            self.assertGreater(original[key], 0)
            self.assertEqual(original[key], -mirror[key])
        for key in ("ParamAngleY", "ParamEyeBallY"):
            self.assertEqual(original[key], mirror[key])
        self.assertLess(original["ParamAngleY"], 0)
        self.assertGreater(original["ParamEyeBallY"], 0)
        self.assertGreater(original["ParamBrowLY"], 0)
        self.assertLess(original["ParamBrowRY"], 0)
        self.assertEqual(original["ParamBrowLY"], mirror["ParamBrowRY"])
        self.assertEqual(original["ParamBrowRY"], mirror["ParamBrowLY"])
        inverted = settled(sample, Settings(gains=(.9, .8, .4), invert=(True, True, True)))
        for axis, ratio in zip("XYZ", (-2., -1., -.5)):
            key = "ParamAngle" + axis
            self.assertAlmostEqual(inverted[key], original[key] * ratio)

    def test_extremes_bounded(self):
        for sign in (-1, 1):
            values = settled(Sample(**{key: sign * 100. for key in Sample.__annotations__}))
            for axis, limit in zip("XYZ", (10, 30, 30)):
                self.assertAlmostEqual(values.pop("ParamAngle" + axis), sign * limit, places=6)
            for key, value in values.items():
                low = 0 if key.endswith(("Open", "OpenY", "Round")) else -1
                self.assertLessEqual(low, value)
                self.assertLessEqual(value, 1.)

    def test_drop_hold_decay_and_reacquisition(self):
        mapper = Mapper()
        sample = Sample(yaw=20, blink_r=.85)
        for i in range(61):
            before = mapper.step(sample, i / 60)
        self.assertEqual(mapper.step(None, 1.09), before)
        fading = mapper.step(Sample(yaw=float("nan")), 1.30)
        self.assertAlmostEqual(fading["ParamAngleX"] / before["ParamAngleX"], .367879, places=5)
        after = mapper.step(None, 3)
        self.assertLess(after["ParamAngleX"], .001)
        self.assertGreater(after["ParamEyeROpen"], .999)
        acquired = mapper.step(sample, 3.016)
        self.assertLess(after["ParamAngleX"], acquired["ParamAngleX"])
        self.assertLess(acquired["ParamAngleX"], before["ParamAngleX"])
        self.assertGreater(acquired["ParamEyeROpen"], before["ParamEyeROpen"])

    def test_time_based_smoothing(self):
        def run(fps):
            mapper = Mapper()
            mapper.step(Sample(), 0)
            for tick in range(1, fps // 10 + 1):
                values = mapper.step(Sample(yaw=12, opening=.2, blink_r=.8), tick / fps)
            return values
        slow, fast = run(30), run(120)
        for key in slow:
            self.assertAlmostEqual(slow[key], fast[key])
