from contextlib import closing
import io
import unittest
from urllib.request import urlopen, Request
from urllib.error import HTTPError

try:
    from PySide6.QtGui import QImage,QColor
    from facecapture.obs_source import ObsSource
except ImportError:
    QImage=None


@unittest.skipIf(QImage is None,"requires PySide6")
class ObsSourceTests(unittest.TestCase):
    def test_transparent_frames_and_loopback(self):
        with closing(ObsSource(port=0)) as source:
            self.assertEqual(source.server.server_address[0],"127.0.0.1")
            with urlopen(source.url,timeout=3) as response:
                self.assertIn(b"background:transparent",response.read())
            with self.assertRaises(HTTPError) as exc:
                urlopen(source.url+"frame",timeout=3)
            self.assertEqual(exc.exception.code,410)
            image=QImage(8,8,QImage.Format.Format_RGBA8888_Premultiplied)
            image.fill(QColor(0,0,0,0))
            image.setPixelColor(2,3,QColor(20,90,40,255))
            image.setPixelColor(1,1,QColor(100,50,30,128))
            source.publish(image)
            with urlopen(source.url+"frame?after=-1",timeout=3) as response:
                self.assertEqual(response.headers["Content-Type"],"application/octet-stream")
                seq=response.headers["X-Frame-Id"]
                raw=response.read()
                w,h=int(response.headers["X-Frame-Width"]),int(response.headers["X-Frame-Height"])
                self.assertEqual(len(raw),w*h*4)
                got=QImage(raw,w,h,w*4,QImage.Format.Format_RGBA8888).copy()
                self.assertEqual(got.pixelColor(0,0).alpha(),0)
                self.assertEqual(got.pixelColor(2,3),QColor(20,90,40,255))
                self.assertEqual(got.pixelColor(1,1).alpha(),128)
            with urlopen(source.url+"frame?after="+seq,timeout=3) as response:
                self.assertEqual(response.status,204)
            source.publish(QImage())
            with self.assertRaises(HTTPError) as exc:
                urlopen(source.url+"frame",timeout=3)
            self.assertEqual(exc.exception.code,410)
            with self.assertRaises(HTTPError) as exc:
                urlopen(Request(source.url,headers={"Host":"foreign.invalid"}),timeout=3)
            self.assertEqual(exc.exception.code,403)
            with self.assertRaises(HTTPError) as exc:
                urlopen(source.url+"other",timeout=3)
            self.assertEqual(exc.exception.code,404)
        self.assertTrue(source.closed)
        source.close()
