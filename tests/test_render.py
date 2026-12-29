import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from facecapture.assets import Problem, inspect_model
from facecapture.diagnostics import doctor, weight_report
from facecapture.mapping import NEUTRAL, OPTIONAL_LIPS
from facecapture.render import Parameter, Rig, match_ids, missing_message


def fake_model(root):
    root = Path(root)
    (root / "model.moc3").write_bytes(b"MOC3" + bytes(128))
    (root / "tex.png").write_bytes(b"dummy")
    (root / "hair.json").write_text("{}")
    path = root / "demo.model3.json"
    path.write_text(json.dumps({"Version": 3, "FileReferences": {
        "Moc": "model.moc3", "Textures": ["tex.png"], "Physics": "hair.json"}}))
    return path


class RenderTests(unittest.TestCase):
    def test_runtime_ids_clamp_and_physics_order(self):
        model = Mock()
        model.GetParamIds.return_value = ["ParamHairFront", "ParamAngleX", "EyeLOpen", "Unused"]
        model.GetParamMinById.side_effect = lambda k: -4 if k == "ParamAngleX" else .2
        model.GetParamDefaultById.side_effect = lambda k: 0 if k == "ParamAngleX" else 1
        model.GetParamMaxById.side_effect = lambda k: 5 if k == "ParamAngleX" else 1
        model.GetParamValueById.side_effect = [4.9, .21]
        rig = Rig(model, True)
        self.assertEqual(len(rig.specs), 2)
        self.assertIn("ParamJawOpen", missing_message(rig.specs))
        actual = rig.draw(dict(NEUTRAL, ParamAngleX=10, ParamEyeLOpen=0), .8)
        self.assertEqual(actual, {"ParamAngleX": 4.9, "ParamEyeLOpen": .21})
        model.SetAutoBlink.assert_called_once_with(False)
        model.SetAutoBreath.assert_called_once_with(False)
        model.StopAllMotions.assert_called_once()
        model.Update.assert_not_called()
        model.StartMotion.assert_not_called()
        self.assertEqual([c.args for c in model.SetParamById.call_args_list],
                         [("ParamAngleX", 5), ("EyeLOpen", .2)])
        model.UpdatePhysics.assert_called_once_with(.1)
        self.assertEqual([c[0] for c in model.method_calls[-6:]], [
            "SetParamById", "SetParamById", "UpdatePhysics", "Draw",
            "GetParamValueById", "GetParamValueById"])

    def test_missing_parameters_and_invalid_ranges(self):
        model = Mock()
        model.GetParamIds.return_value = ["ParamHairFront"]
        with self.assertRaisesRegex(Problem, "没有可驱动"):
            Rig(model, True)
        self.assertEqual(missing_message(NEUTRAL), "")
        self.assertEqual(missing_message(set(NEUTRAL)-OPTIONAL_LIPS), "")
        with self.assertRaises(Problem):
            Parameter("ParamAngleX", 1, 0, 10)
        with self.assertRaises(Problem):
            Parameter("ParamAngleX", -1, 0, float("inf"))
        with self.assertRaises(Problem):
            Parameter("ParamAngleX", -1, 0, 1).clamp(float("nan"))

    def test_legacy_cdi(self):
        # Synthetic metadata replaces the private neighboring avatar fixture.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = fake_model(root)
            missing = {"ParamJawOpen", "ParamMouthRound", "ParamMouthWidth"} | OPTIONAL_LIPS
            ids = sorted(set(NEUTRAL) - missing)
            (root / "info.cdi3.json").write_text(json.dumps({
                "Parameters": [{"Id": i} for i in ids]
            }))
            data = json.loads(path.read_text())
            data["FileReferences"]["DisplayInfo"] = "info.cdi3.json"
            path.write_text(json.dumps(data))
            physics, ids = inspect_model(path)
            self.assertTrue(physics)
            self.assertEqual(set(NEUTRAL) - match_ids(ids).keys(), missing)

    def test_model_file_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fake_model(tmp)
            self.assertEqual(inspect_model(path), (True, None))
            original = path.read_text()
            for invalid in ("../test.png", "https://example.invalid/tex.png", "missing.png"):
                path.write_text(original.replace("tex.png", invalid))
                with self.assertRaises(Problem):
                    inspect_model(path)

    def test_dependency_report(self):
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print") as output, \
                patch("facecapture.diagnostics.available", return_value=False), \
                patch("facecapture.diagnostics.Worker") as worker:
            self.assertEqual(doctor(fake_model(tmp), Path(tmp) / "bad.task"), 1)
            worker.assert_not_called()
            for msg in ("live2d", "cv2", "mediapipe", "face_landmarker.task"):
                self.assertIn(msg, str(output.call_args_list))

    def test_local_weight_notices_without_extracting(self):
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print") as output:
            task = Path(tmp) / "synthetic.task"
            with ZipFile(task, "w") as archive:
                archive.writestr("metadata/LICENSE.txt", "test")
                archive.writestr("NOTICE", "test")
                archive.writestr("ignore.tflite", "test")
            weight_report(task)
            self.assertEqual(len(output.call_args_list[0].args[1]), 64)
            self.assertIn("2 个 LICENSE", output.call_args_list[1].args[0])
            self.assertEqual(list(Path(tmp).iterdir()), [task])
