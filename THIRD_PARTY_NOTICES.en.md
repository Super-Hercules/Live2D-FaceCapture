# Third-party notices

[简体中文](THIRD_PARTY_NOTICES.md) | English

This repository includes original project source, synthetic tests, documentation, and an OpenGL surface file retaining its MIT license. MITNC-1.0 does not replace the independent licenses of third-party dependencies, assets, model files, or library code.

| Project | License and source | Distribution |
| --- | --- | --- |
| Live2D-Debugger | MIT; [upstream project](https://github.com/Super-Hercules/Live2D-Debugger) and [retained notice](LICENSE.Live2D-Debugger) | `facecapture/surface.py` remains MIT as an explicit exception to the repository license. |
| PySide6-Essentials / Shiboken6 / Qt | [LGPLv3 / GPLv3 or commercial license](https://doc.qt.io/qtforpython-6/); [third-party notices](https://doc.qt.io/qtforpython-6/licenses.html) | Installed separately; the release uses LGPL-available modules and does not include library binaries. Comply with LGPL rights to replace or relink the library and reverse engineer for debugging library modifications. |
| MediaPipe | [Apache-2.0](https://github.com/google-ai-edge/mediapipe/blob/master/LICENSE) | Installed separately; Face Landmarker weights have separate model cards and terms and are not included. |
| OpenCV | [Apache-2.0](https://opencv.org/license/); bundled wheel components have additional notices | Installed separately. |
| NumPy | [NumPy license](https://numpy.org/doc/stable/license.html); primarily BSD-3-Clause plus distribution notices | Installed separately. |
| PyOpenGL | [BSD-3-Clause and other notices](https://pypi.org/project/PyOpenGL/) | Installed separately. |
| pygame-ce | [LGPL](https://github.com/pygame-community/pygame-ce), optional | Installed separately; unnecessary with EGL. |
| live2d-py | [MIT project source](https://github.com/EasyLive2D/live2d-py); Cubism SDK/Core under separate terms | Not redistributed; users obtain an authorized compatible runtime. |
| scrcpy / adb / v4l2loopback | [scrcpy Apache-2.0](https://github.com/Genymobile/scrcpy), Android Platform Tools terms, [v4l2loopback GPL-2.0](https://github.com/v4l2loopback/v4l2loopback) | Optional programs and kernel module installed separately through the operating system; not bundled. |

## Cubism publication terms

Live2D Cubism Core is proprietary; [official Core documentation](https://docs.live2d.com/en/cubism-sdk-manual/cubism-core/) directs users to obtain it through the official SDK. This repository does not include Core, SDK binaries, examples, or user avatars. Obtain rights to runtime materials independently. Before bundling a runtime, distributing an executable application, commercial release, or using Live2D branding, review the [Live2D SDK Release License](https://www.live2d.com/en/sdk/license/) and applicable development, publication, and asset terms. Contact the rights holder if needed. Publishing source without third-party binaries is not a substitute for a license review.

The MITNC-1.0 license text is from [the-shop/mitnc](https://github.com/the-shop/mitnc/blob/main/versions/MITNC-1.0/LICENSE); only the project copyright line was replaced.
