# 第三方许可与来源

简体中文 | [English](THIRD_PARTY_NOTICES.en.md)

本仓库只包含项目原创源码、合成测试、文档以及明确保留 MIT 许可的 OpenGL 表面文件。项目本身的 MITNC-1.0 不覆盖独立第三方依赖、各自素材、模型文件或库的代码。

| 项目 | 许可证与出处 | 本仓库内情况 |
| --- | --- | --- |
| Live2D-Debugger | MIT，见 [原项目](https://github.com/Super-Hercules/Live2D-Debugger) 和 [保留的版权通知](LICENSE.Live2D-Debugger) | `facecapture/surface.py` 采用 MIT，作为本仓库许可证的明确例外 |
| PySide6-Essentials / Shiboken6 / Qt | [LGPLv3 / GPLv3 或商业许可](https://doc.qt.io/qtforpython-6/)，另见各组件[第三方声明](https://doc.qt.io/qtforpython-6/licenses.html) | 独立安装；本发布方案采用 LGPL 可用模块，不包含库二进制。遵守 LGPL 关于用户替换、重新链接及为调试库修改而逆向工程的权利；此仓库许可不限制第三方库的独立使用。 |
| MediaPipe | [Apache-2.0](https://github.com/google-ai-edge/mediapipe/blob/master/LICENSE) | 独立安装。Face Landmarker 权重另有模型卡与条款，不附带、不改变权重许可。 |
| OpenCV | [Apache-2.0](https://opencv.org/license/)，wheel 捆绑组件另有声明 | 独立安装 |
| NumPy | [NumPy license](https://numpy.org/doc/stable/license.html)，主体 BSD-3-Clause，分发包有其他声明 | 独立安装 |
| PyOpenGL | [BSD-3-Clause 等声明](https://pypi.org/project/PyOpenGL/) | 独立安装 |
| pygame-ce | [LGPL](https://github.com/pygame-community/pygame-ce)，可选 | 独立安装；使用 EGL 时非必需 |
| live2d-py | [MIT 项目源码](https://github.com/EasyLive2D/live2d-py)；Cubism SDK/Core 属独立条款 | 不随仓库分发。用户自行取得兼容且授权的运行时 |
| scrcpy / adb / v4l2loopback | [scrcpy Apache-2.0](https://github.com/Genymobile/scrcpy)、Android Platform Tools 对应许可、[v4l2loopback GPL-2.0](https://github.com/v4l2loopback/v4l2loopback) | 可选系统程序/内核模块，使用操作系统提供的独立安装，不随程序分发 |

## Cubism 发布说明

Live2D Cubism Core 是专有组件，官方[Core 文档](https://docs.live2d.com/en/cubism-sdk-manual/cubism-core/)指出从官方 SDK 获取。仓库不含 Core、SDK 二进制、示例或用户角色；运行时所用内容须分别获得权限。若后续计划打包运行时、发布可执行应用、商业发行或使用 Live2D 品牌，应先核对 [Live2D SDK Release License](https://www.live2d.com/en/sdk/license/) 与适用的开发、发布和素材条款，必要时向权利方确认。源码不捆绑第三方库不能替代相关许可审查。

MITNC 许可证全文来自 [the-shop/mitnc](https://github.com/the-shop/mitnc/blob/main/versions/MITNC-1.0/LICENSE)，版本 MITNC-1.0，项目版权行已替换；其他文本保持原样。
