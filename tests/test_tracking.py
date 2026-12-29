from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from facecapture.assets import Problem
from facecapture.detector import DetectorError
from facecapture.mapping import NEUTRAL
from facecapture.sample import Sample
from facecapture.tracking import Tracker
from facecapture.workers import capture, rotate_frame


class TrackingTests(unittest.TestCase):
    def test_calibration_counts_fresh_results_only(self):
        tracker = Tracker()
        face = Sample(yaw=9, smile=.18, opening=.12)
        tracker.calibrate()
        tracker.feed(1, face)
        tracker.feed(1, face)
        self.assertEqual(len(tracker.batch), 1)
        tracker.feed(1.05, None)
        self.assertEqual(tracker.batch, [])
        tracker.feed(1.1, face)
        for n in range(14):
            tracker.feed(2 + n / 30, face)
        self.assertEqual(len(tracker.batch), 14)
        self.assertFalse(tracker.calibrated)
        tracker.feed(2.48, face)
        self.assertTrue(tracker.calibrated)
        self.assertIsNone(tracker.batch)
        self.assertEqual(tracker.step(2.5), NEUTRAL)

    def test_directional_calibration_delay_and_retry(self):
        tracker = Tracker()
        with self.assertRaises(ValueError):
            tracker.calibrate_gaze(1,0.)
        tracker.calibrate()
        base=Sample(gaze_y=.1)
        for i in range(15):tracker.feed(1+i*.03,base)
        self.assertTrue(tracker.calibrated)
        tracker.calibrate_gaze(1,2.)
        for i in range(15):tracker.feed(2+i*.03,base)
        self.assertEqual(tracker.batch,[])
        up=Sample(gaze_y=.27)
        for i in range(15):tracker.feed(2.71+i*.03,up)
        self.assertEqual(tracker.gaze_calibrated,{1})
        self.assertAlmostEqual(tracker.mapper.gaze_y_spans[1],.17)
        tracker.calibrate_gaze(-1,4.)
        for i in range(15):tracker.feed(4.71+i*.03,up)
        self.assertEqual(tracker.gaze_calibrated,{1})
        self.assertIn("未更新",tracker.gaze_feedback)
        tracker.calibrate_gaze(-1,6.)
        down=Sample(gaze_y=-.48)
        tracker.feed(6.71,down)
        tracker.feed(6.74,None)
        self.assertEqual(tracker.batch,[])
        for i in range(15):tracker.feed(6.77+i*.03,down)
        self.assertEqual(tracker.gaze_calibrated,{-1,1})
        self.assertAlmostEqual(tracker.mapper.gaze_y_spans[-1],.58)
        tracker.calibrate()
        for i in range(15):tracker.feed(8+i*.03,base)
        self.assertEqual(tracker.gaze_calibrated,set())
        self.assertEqual(tracker.mapper.gaze_y_spans,{-1:.8,1:.8})

    def test_stalled_camera_decays(self):
        tracker = Tracker()
        tracker.feed(1, Sample(yaw=22, blink_r=.9))
        turning = tracker.step(1.1)
        self.assertGreater(turning["ParamAngleX"], 0)
        self.assertIsNone(tracker.current(1.3))
        resting = tracker.step(2.3)
        self.assertLess(resting["ParamAngleX"], .05)
        self.assertGreater(resting["ParamEyeROpen"], .99)


@patch("facecapture.platform_support.platform_name", new=lambda: "linux")
@patch("facecapture.workers.Detector")
class CameraTests(unittest.TestCase):
    """The detector and its cv2 attribute are always mocks."""
    def test_no_camera(self, factory):
        pipe = Mock()
        pipe.poll.return_value = False
        cv = factory.return_value.__enter__.return_value.cv2
        device = cv.VideoCapture.return_value
        device.isOpened.return_value = False
        with self.assertRaisesRegex(Problem, "无法打开 /dev/video4"):
            capture(pipe, 4, Path("unused"))
        cv.VideoCapture.assert_called_once_with(4, cv.CAP_V4L2)
        device.release.assert_called_once()
        device.read.assert_not_called()

    def test_cancel_during_initialization(self, factory):
        pipe = Mock()
        pipe.poll.return_value = True
        capture(pipe, 0, Path("unused"))
        factory.return_value.__enter__.return_value.cv2.VideoCapture.assert_not_called()

    def test_missing_dependency_and_invalid_device(self, factory):
        for bad in (-1, "http://example.invalid", 256, True):
            with self.assertRaises(Problem):
                capture(Mock(), bad, Path("unused"))
        factory.assert_not_called()
        factory.side_effect = DetectorError("缺少检测器")
        with self.assertRaisesRegex(DetectorError, "缺少检测器"):
            capture(Mock(), 0, Path("unused"))
        factory.return_value.__enter__.return_value.cv2.VideoCapture.assert_not_called()

    def test_frames_stay_in_capture_and_timestamps_increase(self, factory):
        pipe = Mock()
        pipe.poll.side_effect = [False, False, False, True]
        detector = factory.return_value.__enter__.return_value
        device = detector.cv2.VideoCapture.return_value
        frame = object()
        device.read.return_value = (True, frame)
        detector.detect.side_effect = [Sample(blink_l=.5), None]
        with patch("facecapture.workers.monotonic", side_effect=[1.0121, 1.0123]):
            capture(pipe, 2, Path("unused"))
        self.assertEqual([c.args for c in detector.detect.call_args_list],
                         [(frame, 1012), (frame, 1013)])
        self.assertEqual([c.args[0] for c in pipe.send.call_args_list],
                         [(1.0121, Sample(blink_l=.5)), (1.0123, None)])
        device.release.assert_called_once()

    def test_rotation_passed_before_detection(self, factory):
        pipe = Mock()
        pipe.poll.side_effect = [False, False, True]
        detector = factory.return_value.__enter__.return_value
        cv = detector.cv2
        frame, rotated = object(), object()
        cv.VideoCapture.return_value.read.return_value = (True, frame)
        cv.rotate.return_value = rotated
        with patch("facecapture.workers.monotonic", return_value=1.0):
            capture(pipe, 0, Path("unused"), 90)
        cv.rotate.assert_called_once_with(frame, cv.ROTATE_90_CLOCKWISE)
        detector.detect.assert_called_once_with(rotated, 1000)

    def test_invalid_rotation_never_accesses_camera(self, factory):
        with self.assertRaisesRegex(Problem, "旋转"):
            capture(Mock(), 0, Path("unused"), 45)
        factory.assert_not_called()

    def test_device_disconnect(self, factory):
        pipe = Mock()
        pipe.poll.return_value = False
        device = factory.return_value.__enter__.return_value.cv2.VideoCapture.return_value
        device.read.return_value = (False, None)
        with patch("facecapture.workers.sleep"), self.assertRaisesRegex(Problem, "断开"):
            capture(pipe, 0, Path("unused"))
        device.release.assert_called_once()
        self.assertTrue(all(c.args[0][1] is None for c in pipe.send.call_args_list))

class RotationTests(unittest.TestCase):
    def test_all_rotations_real_opencv(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("requires local OpenCV for pixel orientation")
        image = np.arange(6, dtype=np.uint8).reshape(2, 3)
        for angle in (0, 90, 180, 270):
            with self.subTest(angle=angle):
                np.testing.assert_array_equal(
                    rotate_frame(cv2, image, angle),
                    np.rot90(image, -angle // 90))
