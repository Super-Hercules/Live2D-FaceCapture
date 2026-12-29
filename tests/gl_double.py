"""Simulated SDK methods. Draw a test rectangle with real OpenGL, never a model."""
from facecapture.mapping import NEUTRAL


def init():
    pass


def glInit():
    global gl
    from OpenGL import GL as gl
    return True


def clearBuffer(*rgba):
    gl.glClearColor(*rgba)
    gl.glClear(gl.GL_COLOR_BUFFER_BIT)


def dispose():
    pass


class Model:
    def LoadModelJson(self, path):
        self.values = NEUTRAL.copy()
        self.last = ""
        return path.endswith("demo.model3.json")

    def Resize(self, w, h):
        self.w, self.h = w, h

    def StopAllMotions(self):
        self.last = "stopped"

    def GetParamIds(self):
        return list(self.values)

    def GetParamMinById(self, key):
        if key.startswith("ParamAngle"):
            return -10 if key.endswith("X") else -30
        return 0 if key.endswith(("Open", "OpenY", "Round")) or key.startswith("ParamMouthCorner") or key == "ParamMouthPucker" else -1

    def GetParamMaxById(self, key):
        return -self.GetParamMinById(key) if key.startswith("ParamAngle") else 1

    def GetParamDefaultById(self, key):
        return NEUTRAL[key]

    def GetParamValueById(self, key):
        return self.values[key]

    def SetParamById(self, key, value):
        assert self.last in ("drawn", "stopped", "updated")
        self.values[key] = value
        self.last = "updated"

    def UpdatePhysics(self, dt):
        assert self.last == "updated" and 0 < dt <= .1
        self.last = "physics"

    def Draw(self):
        assert self.last == "physics"
        gl.glEnable(gl.GL_SCISSOR_TEST)
        gl.glScissor(0, 0, self.w // 2, self.h // 2)
        clearBuffer(self.values["ParamEyeLOpen"], 0, self.values["ParamMouthOpenY"], 1)
        gl.glDisable(gl.GL_SCISSOR_TEST)
        self.last = "drawn"
