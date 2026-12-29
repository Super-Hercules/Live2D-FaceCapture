"""Loopback-only transparent OBS browser source.

The server receives only the already-rendered Live2D image, never camera
frames, session credentials, microphone data, or the desktop.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Condition, Thread
from time import monotonic
from urllib.parse import parse_qs, urlsplit

from PySide6.QtGui import QImage

PORT = 18769

PAGE = b"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>html,body{margin:0;width:100%;height:100%;overflow:hidden;background:transparent}
canvas{display:block;width:100vw;height:100vh;object-fit:contain}</style></head>
<body><canvas id="avatar" width="768" height="768"></canvas>
<script>
const canvas=document.getElementById('avatar'),ctx=canvas.getContext('2d',{alpha:true});
let after=-1;
function clear(){ctx.clearRect(0,0,canvas.width,canvas.height)}
async function next(){
  const begin=performance.now();
  try{
    const response=await fetch('/frame?after='+after,{cache:'no-store'});
    if(response.status===200){
      const width=Number(response.headers.get('X-Frame-Width'));
      const height=Number(response.headers.get('X-Frame-Height'));
      const pixels=new Uint8ClampedArray(await response.arrayBuffer());
      if(canvas.width!==width||canvas.height!==height){
        canvas.width=width;canvas.height=height;
      }
      ctx.putImageData(new ImageData(pixels,width,height),0,0);
      after=Number(response.headers.get('X-Frame-Id'));
    } else if(response.status===410){
      clear();after=-1;
    } else if(response.status!==204){throw Error('frame unavailable')}
    setTimeout(next,Math.max(1,33-(performance.now()-begin)));
  }catch(e){clear();after=-1;setTimeout(next,500)}
}
next();
</script></body></html>"""


def rgba_bytes(image):
    # Canvas ImageData expects straight, rather than premultiplied, RGBA.
    # A raw frame avoids expensive PNG encode/decode on the live path.
    straight=image.convertToFormat(QImage.Format.Format_RGBA8888)
    return bytes(straight.constBits()[:straight.sizeInBytes()])


class _Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def answer(self,status,body=b'',kind=None,seq=None,size=None):
        self.send_response(status)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        if kind:
            self.send_header("Content-Type",kind)
        if seq is not None:
            self.send_header("X-Frame-Id",str(seq))
        if size is not None:
            self.send_header("X-Frame-Width",str(size[0]))
            self.send_header("X-Frame-Height",str(size[1]))
        if kind=="text/html; charset=utf-8":
            self.send_header("Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src blob:; frame-ancestors 'none'")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        store=self.server.store
        # Do not answer requests routed via a foreign DNS name or Origin.
        host=f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host")!=host or self.headers.get("Origin") not in (None,f"http://{host}"):
            self.answer(403)
            return
        url=urlsplit(self.path)
        try:
            if url.path=="/" and not url.query:
                self.answer(200,PAGE,"text/html; charset=utf-8")
            elif url.path=="/frame":
                try:
                    after=int(parse_qs(url.query).get("after",["-1"])[0])
                except ValueError:
                    self.answer(400)
                    return
                seq,image=store.get(after)
                if image is None:
                    self.answer(410)
                elif seq==after:
                    self.answer(204)
                else:
                    self.answer(200,rgba_bytes(image),"application/octet-stream",seq,(image.width(),image.height()))
            else:
                self.answer(404)
        except (BrokenPipeError,ConnectionResetError,TimeoutError):
            pass


class ObsSource:
    def __init__(self,port=PORT):
        self.cv=Condition()
        self.sequence=0
        self.image=None
        self.updated=0.
        self.closed=False
        self.server=ThreadingHTTPServer(("127.0.0.1",port),_Handler)
        self.server.store=self
        self.thread=Thread(target=lambda:self.server.serve_forever(poll_interval=.1),daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_port}/"

    def publish(self,image):
        # QImage is detached from shared GL buffers before publish; a new
        # wrapper keeps the immutable pixels alive for the request thread.
        with self.cv:
            self.image=QImage(image) if not image.isNull() else None
            self.sequence+=1
            self.updated=monotonic()
            self.cv.notify_all()

    def get(self,after):
        with self.cv:
            if not self.closed and self.image is not None and self.sequence==after:
                self.cv.wait(.2)
            if self.closed or self.image is None or monotonic()-self.updated>1.0:
                return self.sequence,None
            return self.sequence,self.image

    def close(self):
        with self.cv:
            if self.closed:
                return
            self.closed=True
            self.image=None
            self.cv.notify_all()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=.5)
