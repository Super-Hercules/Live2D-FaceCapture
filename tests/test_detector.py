"""Synthetic MediaPipe Tasks contract. No camera, weights or native detector."""
from math import cos, radians, sin
from types import SimpleNamespace as Obj
import sys
import unittest
from unittest.mock import Mock, patch

from facecapture.detector import Detector, DetectorError, features, iris_vertical, iris_candidates


def result_for(yaw=0, pitch=0, roll=0, **expression):
    # These are pixel positions in a 640 x 480 frame.
    def point(x, y, z=0):
        return Obj(x=x / 640, y=y / 480, z=z / 640)

    points = [None] * 478
    points[33], points[263] = point(100, 150), point(300, 150)
    points[61], points[291] = point(140, 250), point(260, 250, 50)
    points[13], points[14] = point(200, 237), point(200, 263)

    cy, cp, cr = map(cos, map(radians, (yaw, pitch, roll)))
    sy, sp, sr = map(sin, map(radians, (yaw, pitch, roll)))
    matrix = [
        [cr*cy, -cr*sy*sp-sr*cp, cr*sy*cp-sr*sp, 12],
        [sr*cy, -sr*sy*sp+cr*cp, sr*sy*cp+cr*sp, -15],
        [-sy, -cy*sp, cy*cp, -55],
        [0, 0, 0, 1],
    ]
    names = ['browInnerUp', 'jawOpen', 'mouthPucker', 'mouthFunnel', 'mouthRollUpper', 'mouthRollLower']
    names.extend(prefix + side for prefix in ('mouthUpperUp','mouthLowerDown','mouthPress') for side in ('Left','Right'))
    names.extend(prefix + side for prefix in (
        'eyeBlink', 'eyeLookOut', 'eyeLookIn', 'eyeLookUp', 'eyeLookDown',
        'browOuterUp', 'browDown', 'mouthSmile', 'mouthFrown',
    ) for side in ('Left', 'Right'))
    scores = [Obj(category_name=k, score=expression.get(k, 0)) for k in names]
    return Obj(face_landmarks=[points], face_blendshapes=[scores],
               facial_transformation_matrixes=[matrix])


class DetectorTests(unittest.TestCase):
    def test_pose_lip_ratios_and_expression_sources(self):
        result = result_for(-10, 20, 30, eyeBlinkLeft=.9, eyeBlinkRight=.05,
                            eyeLookOutLeft=.5, eyeLookInRight=.6, eyeLookDownRight=.4,
                            browOuterUpLeft=.6, browDownRight=.5, mouthSmileRight=.8,
                            mouthPucker=.7, mouthFunnel=.2, jawOpen=.3)
        sample = features(result, 640, 480)
        for key, value in dict(yaw=-10, pitch=20, roll=30, blink_l=.9, blink_r=.05,
                               gaze_x=.55, gaze_y=-.2, brow_l=.3, brow_r=-.5,
                               opening=.2, width=.65, smile=.4, roundness=.7, jaw=.3, pucker=.57).items():
            self.assertAlmostEqual(getattr(sample, key), value, msg=key)

    def test_iris_geometry_and_closed_eye_rejection(self):
        result = result_for()
        pts=result.face_landmarks[0]
        def pt(x,y):return Obj(x=x/640,y=y/480,z=0.)
        pts[33],pts[133],pts[468]=pt(100,150),pt(140,150),pt(120,146)
        pts[362],pts[263],pts[473]=pt(260,150),pt(300,150),pt(280,146)
        s=features(result,640,480)
        self.assertAlmostEqual(s.iris_gaze_y,.4)
        self.assertEqual(s.iris_valid,1.)
        pts[468]=pt(120,156)
        self.assertAlmostEqual(iris_vertical(pts,640,480,0.,0.)[0],-.1)
        self.assertAlmostEqual(iris_vertical(pts,640,480,1.,0.)[0],-.6)
        self.assertEqual(iris_vertical(pts,640,480,1.,1.),(0.,0.))
        # 45 degree rotation of this eye, same four-pixel local up offset.
        pts[33],pts[133],pts[468]=pt(100,100),pt(128.284271,128.284271),pt(116.970563,111.313708)
        self.assertAlmostEqual(iris_vertical(pts,640,480,1.,0.)[0],.4,places=5)

    def test_adaptive_iris_aperture_and_per_eye_signal(self):
        pts=result_for().face_landmarks[0]
        def pt(x,y):return Obj(x=x/640,y=y/480,z=0.)
        pts[33],pts[133],pts[468]=pt(100,150),pt(140,150),pt(120,146)
        pts[159],pts[145]=pt(120,140),pt(120,156)
        pts[362],pts[263],pts[473]=pt(260,150),pt(300,150),pt(280,146)
        pts[386],pts[374]=pt(280,140),pt(280,156)
        v=iris_candidates(pts,640,480,0.,0.)
        self.assertAlmostEqual(v["iris_r_y"],.4)
        self.assertAlmostEqual(v["lid_r_y"],.25)
        # Same iris center but altered lid-relative position. Independent
        # eye signals survive loss of one eye.
        pts[159]=pt(120,144)
        v=iris_candidates(pts,640,480,1.,0.)
        self.assertAlmostEqual(v["lid_r_y"],2/3)
        self.assertNotIn("lid_l_y",v)
        pts[159]=pt(120,154)
        self.assertNotIn("lid_r_y",iris_candidates(pts,640,480,1.,0.))
        self.assertEqual(iris_candidates(pts,640,480,1.,1.),{})

    def test_independent_lip_signals(self):
        sample = features(result_for(mouthUpperUpLeft=.8, mouthUpperUpRight=.4,
                                      mouthLowerDownLeft=.1, mouthLowerDownRight=.3,
                                      mouthRollLower=.5, mouthSmileLeft=.9, mouthSmileRight=.2), 640, 480)
        self.assertAlmostEqual(sample.lip_upper, .6)
        self.assertAlmostEqual(sample.lip_lower, -.3)
        self.assertAlmostEqual(sample.smile_l, .9)
        self.assertAlmostEqual(sample.smile_r, .2)

    def test_pucker_separate_from_funnel(self):
        self.assertEqual(features(result_for(mouthFunnel=.9),640,480).pucker,0.)
        self.assertAlmostEqual(features(result_for(mouthPucker=.9,mouthFunnel=.1),640,480).pucker,.835)
        self.assertAlmostEqual(features(result_for(mouthFunnel=.9),640,480).roundness,.9)

    def test_lost_face_and_degenerate_samples(self):
        self.assertIsNone(features(Obj(face_landmarks=[]), 640, 480))
        self.assertIsNone(features(result_for(jawOpen=float('nan')), 640, 480))
        result = result_for()
        result.face_landmarks[0][61] = result.face_landmarks[0][291]
        self.assertIsNone(features(result, 640, 480))
        with self.assertRaisesRegex(DetectorError, "类别"):
            result = result_for()
            result.face_blendshapes[0].pop()
            features(result, 640, 480)

    def test_safe_diagnostics(self):
        with patch.dict(sys.modules, mediapipe=None, cv2=Mock()):
            with self.assertRaisesRegex(DetectorError, "MediaPipe"):
                Detector("unused")
        with patch.dict(sys.modules, mediapipe=Mock(), cv2=Mock()):
            with self.assertRaisesRegex(DetectorError, "缺失"):
                Detector("absent-file.task")

    def test_local_video_cpu_and_cleanup(self):
        mp, cv2 = Mock(), Mock()
        base, vision = mp.tasks.BaseOptions, mp.tasks.vision
        task = vision.FaceLandmarker.create_from_options.return_value
        task.detect_for_video.return_value = result_for(eyeBlinkRight=.9)
        cv2.cvtColor.return_value = Obj(shape=(480, 640, 3))
        frame = object()
        with patch.dict(sys.modules, mediapipe=mp, cv2=cv2), \
                patch('pathlib.Path.read_bytes', return_value=b'local'), \
                Detector("example.task") as detector:
            self.assertEqual(detector.detect(frame, 171).blink_r, .9)
        base.assert_called_once_with(model_asset_buffer=b'local', delegate=base.Delegate.CPU)
        vision.FaceLandmarkerOptions.assert_called_once_with(
            base_options=base.return_value, running_mode=vision.RunningMode.VIDEO,
            num_faces=1, output_face_blendshapes=True, output_facial_transformation_matrixes=True)
        cv2.cvtColor.assert_called_once_with(frame, cv2.COLOR_BGR2RGB)
        task.detect_for_video.assert_called_once_with(mp.Image.return_value, 171)
        task.close.assert_called_once()
