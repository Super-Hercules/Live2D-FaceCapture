from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from contextlib import closing
from facecapture.render_quality import size_for,load_quality,save_quality
from facecapture.workers import RenderWorker
from tests.test_integration import mock_runtime

class QualityTests(unittest.TestCase):
    def test_auto_and_explicit(self):
        self.assertEqual(size_for('/Models/Full-01/full-v01/runtime/portrait.model3.json'),(2048,2048))
        self.assertEqual(size_for('/Models/Bust-01/bust-v02/runtime/portrait.model3.json'),(1536,1536))
        self.assertEqual(size_for('/Head/runtime/portrait.model3.json'),(768,768))
        self.assertEqual(size_for('/Models/Full-01/runtime/portrait.model3.json',3072),(3072,3072))
    def test_persistence(self):
        with TemporaryDirectory() as t:
            p=Path(t)/'q.json'
            self.assertEqual(load_quality(p),0)
            save_quality(2048,p);self.assertEqual(load_quality(p),2048)
            p.write_text('[]');self.assertEqual(load_quality(p),0)
    def test_highres_real_ipc(self):
        with mock_runtime() as model, closing(RenderWorker(model,(1536,1536))) as w:
            self.assertEqual(len(w.buffer),1536*1536*4)
            self.assertIsNotNone(w.receive(15))
            self.assertEqual(w.buffer[:4],[255,0,0,255])
            self.assertEqual(w.buffer[-4:],[0,0,0,0])
