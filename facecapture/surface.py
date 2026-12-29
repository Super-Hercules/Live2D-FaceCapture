# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Live2D Debugger contributors
"""OpenGL surface adapted from Live2D-Debugger (see LICENSE.Live2D-Debugger)."""
import os

from .assets import Problem, require


class Surface:
    """Desktop OpenGL, with an RGBA target independent of the desktop scale."""
    def __init__(self):
        self.pg = self.egl = self.gl = None
        self.fbo = self.color = self.depth = 0
        self.size = None

    def open(self, driver):
        if driver == "egl":
            os.environ["PYOPENGL_PLATFORM"] = "egl"
            os.environ["EGL_PLATFORM"] = "surfaceless"
            from OpenGL import EGL as e
            self.egl = e
            self.display = d = e.eglGetDisplay(e.EGL_DEFAULT_DISPLAY)
            e.eglInitialize(d, None, None)
            e.eglBindAPI(e.EGL_OPENGL_API)
            attrs = (e.EGLint * 5)(e.EGL_SURFACE_TYPE, e.EGL_PBUFFER_BIT,
                                  e.EGL_RENDERABLE_TYPE, e.EGL_OPENGL_BIT, e.EGL_NONE)
            configs, count = (e.EGLConfig * 1)(), e.EGLint()
            e.eglChooseConfig(d, attrs, configs, 1, count)
            require(count.value, "找不到桌面 OpenGL EGL 配置")
            size = (e.EGLint * 5)(e.EGL_WIDTH, 16, e.EGL_HEIGHT, 16, e.EGL_NONE)
            self.buffer = e.eglCreatePbufferSurface(d, configs[0], size)
            self.context = e.eglCreateContext(d, configs[0], e.EGL_NO_CONTEXT, None)
            e.eglMakeCurrent(d, self.buffer, self.buffer, self.context)
        elif driver == "pygame":
            os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
            import pygame as pg
            self.pg = pg
            pg.display.init()
            pg.display.set_mode((32, 32), pg.OPENGL | pg.DOUBLEBUF | pg.HIDDEN)
        else:
            raise Problem("LIVE2D_GL 只支持 pygame 或 egl")
        from OpenGL import GL
        self.gl = GL
        require(GL.glGetString(GL.GL_VERSION), "没有当前 OpenGL 上下文")

    def bind(self, size):
        g = self.gl
        w, h = size
        if not self.fbo:
            self.fbo = g.glGenFramebuffers(1)
            self.color, self.depth = g.glGenRenderbuffers(2)
        g.glBindFramebuffer(g.GL_FRAMEBUFFER, self.fbo)
        if (w, h) != self.size:
            for buffer, fmt, attachment in (
                (self.color, g.GL_RGBA8, g.GL_COLOR_ATTACHMENT0),
                (self.depth, g.GL_DEPTH24_STENCIL8, g.GL_DEPTH_STENCIL_ATTACHMENT)
            ):
                g.glBindRenderbuffer(g.GL_RENDERBUFFER, buffer)
                g.glRenderbufferStorage(g.GL_RENDERBUFFER, fmt, w, h)
                g.glFramebufferRenderbuffer(g.GL_FRAMEBUFFER, attachment, g.GL_RENDERBUFFER, buffer)
            require(g.glCheckFramebufferStatus(g.GL_FRAMEBUFFER) == g.GL_FRAMEBUFFER_COMPLETE,
                    "OpenGL 帧缓冲不完整")
            self.size = (w, h)
        g.glDisable(g.GL_SCISSOR_TEST)
        g.glColorMask(True, True, True, True)
        g.glViewport(0, 0, w, h)

    def pixels(self):
        g = self.gl
        g.glBindFramebuffer(g.GL_FRAMEBUFFER, self.fbo)
        g.glReadBuffer(g.GL_COLOR_ATTACHMENT0)
        g.glPixelStorei(g.GL_PACK_ALIGNMENT, 1)
        return g.glReadPixels(0, 0, *self.size, g.GL_RGBA, g.GL_UNSIGNED_BYTE)

    def close(self):
        try:
            if self.fbo:
                self.gl.glDeleteRenderbuffers(2, [self.color, self.depth])
                self.gl.glDeleteFramebuffers(1, [self.fbo])
                self.fbo = 0
        finally:
            if self.pg:
                self.pg.quit()
            if self.egl and hasattr(self, "display"):
                e, d = self.egl, self.display
                e.eglMakeCurrent(d, e.EGL_NO_SURFACE, e.EGL_NO_SURFACE, e.EGL_NO_CONTEXT)
                if hasattr(self, "context"):
                    e.eglDestroyContext(d, self.context)
                if hasattr(self, "buffer"):
                    e.eglDestroySurface(d, self.buffer)
                e.eglTerminate(d)
