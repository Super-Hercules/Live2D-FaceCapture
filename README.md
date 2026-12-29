# Live2D FaceCapture

简体中文 | [English](README.en.md)

> **AIGC 声明：** 本项目由 Dot老师 和 GPT 6.3-Astra 辅助生成、编写与迭代，并结合人工测试、选择和反馈。不是 Live2D 官方产品。对第三方依赖及素材的许可义务不因 AI 辅助而改变。

面向 Linux、兼容 Windows x86-64 的本地 Live2D 面部追踪、角色预览和 OBS 输出工具。通过普通摄像头或 Android 手机前置摄像头，使用 MediaPipe Face Landmarker 提取面部特征，并驱动用户自己的 Cubism 3 模型。

**Local Live2D facial tracking and transparent OBS output for Linux and Windows (experimental).** No cloud face-tracking service is required.

[许可证](LICENSE) · [架构说明](docs/ARCHITECTURE.md) · [第三方许可](THIRD_PARTY_NOTICES.md)

## 功能

- 本地模型导入、最近 20 个成功加载的模型、可选模型目录列表；无需修改模型原文件。
- 头部姿态、独立眨眼、眼球追踪、眉毛、嘴部开合、笑容、口宽、圆唇、下颌、独立上下唇和嘴角等参数映射；按模型实际参数范围限制，缺失参数自动跳过。
- 自然脸校准、镜像、画面四方向旋转，以及表情/虹膜/自适应垂直视线模式，支持分别校准向上和向下。
- 合成元音姿态预览、自定义自然待机、平滑失跟/恢复、条件参数固定及滞回、记忆和复位。
- 鼠标拖动、滚轮缩放、复位视图，高分辨率独立渲染（768、1536、2048、3072）。
- Linux 支持 USB 手机摄像头（scrcpy + V4L2 loopback）；Windows 支持普通摄像头及已安装的系统虚拟摄像头。
- OBS 透明浏览器源或独立绿幕角色窗口。无需向外部服务上传摄像头帧。

## 运行环境

已在 Arch Linux x86_64、CPython 3.12、PySide6/Qt 6、OpenGL EGL 环境验证。Windows x86-64 已完成平台代码适配、依赖解析及模拟回归测试，采用 pygame-ce/WGL、Media Foundation 或 DirectShow；尚未在 Windows 实机上验证图形驱动和摄像头。macOS 暂未适配。

Python 依赖和实际测试版本分别置于 [requirements.txt](requirements.txt) 与 [requirements-tested.txt](requirements-tested.txt)。项目仅发布自有程序源码及合成测试，不附带 Live2D 模型、专有 Cubism Core、Face Landmarker 权重、摄像头记录或第三方二进制。

### 1. 安装 Python 依赖

Linux 在仓库根目录执行（需要 Python 3.12；也可用 uv 创建相同版本的虚拟环境）：

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

依赖包括 PySide6-Essentials（Qt Widgets）、NumPy、OpenCV contrib、MediaPipe 和 PyOpenGL。MediaPipe 已依赖 OpenCV contrib，请勿在同一环境重复安装其他提供 cv2 的 wheel。

系统需具备桌面 OpenGL 驱动与 Qt 平台插件。Linux 推荐 EGL；可选 pygame-ce 后端需要另行安装 `pygame-ce`。Windows 安装 requirements.txt 时会自动安装 pygame-ce，并使用 WGL，不依赖 Linux 的 EGL/V4L2。

### 2. 准备授权素材和 Cubism 运行时

- **Live2D 运行时**：使用自己取得、具备合法使用权限的 [live2d-py](https://github.com/EasyLive2D/live2d-py) 1.1.1 兼容运行时，确保当前 Python 能导入顶层 `live2d`，并提供 `init`、`glInit`、`Model`、`clearBuffer`、`dispose` 等 API。如果运行时独立存放，将 `LIVE2D_RUNTIME` 指向包含可导入模块的目录，并确保 Python ABI、OS 与 CPU 架构匹配。Cubism Core 及其发布条件请参阅 [Live2D SDK](https://www.live2d.com/en/sdk/license/)。
- **人脸检测模型**：从 [MediaPipe 官方 Face Landmarker 模型页面](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker#models) 获取完整的 `face_landmarker.task`（需包含关键点、Blendshapes 和变换矩阵）。本项目不重新分发模型权重，下载并遵循对应模型卡和许可。可将文件放在 `models/face_landmarker.task`，或使用 `--task` 指定。
- **角色素材**：准备自己有权使用的 `*.model3.json` 及同目录的 MOC3、纹理和其他引用文件。路径必须指向本地目录内的相对引用，不支持下载或越界访问。可在 GUI 中导入。

### 3. Linux 检查并启动

```bash
# 如果 live2d 已安装在虚拟环境中，可省略这行。
export LIVE2D_RUNTIME=/path/to/authorized-live2d-runtime
export LIVE2D_GL=egl

./start.sh --model /path/to/avatar.model3.json --task /path/to/face_landmarker.task --doctor
./start.sh --model /path/to/avatar.model3.json --check
./start.sh --model /path/to/avatar.model3.json --task /path/to/face_landmarker.task
```

`--doctor` 检查依赖、权重（含本地 SHA-256）和模型引用；`--check` 使用合成表情验证原生参数写入、渲染及像素响应，二者均不开启摄像头。没有明确模型时，可用 GUI 的「打开其他模型」，或把默认模型放在 `models/default/portrait.model3.json`。支持 `--default-model`、重复的 `--catalog-model`，以及 `LIVE2D_PYTHON` 自定义解释器。启动器会优先使用指定解释器或已激活的环境；也可以直接使用当前 Python 环境执行 `python main.py`（参数相同）。

### 4. Windows（实验性）直接启动 main.py

安装 64 位 Python 3.12 后，在 PowerShell 的仓库根目录执行。下面直接调用虚拟环境中的解释器，无需修改执行策略：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# 确认所用 Cubism 运行时及授权后，选择自己取得的 Windows x64 wheel；
# 例如 live2d-py 1.1.1 的官方 PyPI 版本：
.\.venv\Scripts\python.exe -m pip install live2d-py==1.1.1

$env:LIVE2D_GL = "pygame"
.\.venv\Scripts\python.exe main.py --model "C:\Models\avatar.model3.json" --task "C:\Models\face_landmarker.task" --doctor
.\.venv\Scripts\python.exe main.py --model "C:\Models\avatar.model3.json" --check
.\.venv\Scripts\python.exe main.py --model "C:\Models\avatar.model3.json" --task "C:\Models\face_landmarker.task"
```

[MediaPipe 0.10.32](https://pypi.org/project/mediapipe/0.10.32/) 与 [live2d-py 1.1.1](https://pypi.org/project/live2d-py/1.1.1/) 均提供 Windows x64 wheel。也可使用 `LIVE2D_RUNTIME` 指定授权的 Windows 兼容运行时目录；不能直接复制 Linux 的 .so 或虚拟环境。已确认当前依赖可解析，若 DLL 加载失败，检查相应运行时、Python/CPU 架构、OpenGL 驱动及官方 Visual C++ 运行库要求。启动 GUI 不需要 DISPLAY。摄像头按数字编号，默认优先 MSMF、打开失败后尝试 DirectShow；如果设备编号在后端间不同，可设置 `$env:LIVE2D_CAMERA_BACKEND = "msmf"` 或 `"dshow"` 固定后端。

## 实际使用

1. 导入角色并确认模型就绪，选择 Linux 的 `/dev/videoN` 或 Windows 摄像头数字编号，并设置正确的画面旋转角度。
2. 点击「启动摄像头」，面对平时直播的方向，执行「自然脸校准」。调整镜像及增益。
3. 视线异常时切换虹膜或自适应视线；保持头不动，分别进行向上/向下校准。更换手机角度后应重新校准。
4. 根据模型表现选用相应口型、待机及参数固定配置；停止摄像头后可以预览合成元音。程序不进行语音识别或音频采集。

### Android USB 手机摄像头（Linux）

Windows 不提供 V4L2 一键桥接，可使用 Windows 已识别的手机虚拟摄像头，然后在面捕程序中按编号选择。

需要支持摄像头输出的 [scrcpy](https://github.com/Genymobile/scrcpy)、adb、[v4l2loopback](https://github.com/v4l2loopback/v4l2loopback) 和相应内核模块。在手机上授权 USB 调试后，点击「连接手机摄像头」。程序使用前置摄像头 1280×720 / 30 FPS，经专用 `/dev/video42` 传入面捕；无视频播放窗口、无音频采集。首次缺少节点时可通过系统 polkit 授权加载模块，或手动执行：

```bash
sudo modprobe v4l2loopback video_nr=42 card_label='Live2D Phone Camera' exclusive_caps=1
```

兼容早期程序使用的 `OnePlus Camera` 标签；若 video42 是其他摄像头或不同名称的 loopback，不会接管或覆盖。仅接入已存在的兼容外部流，不终止其进程；由本程序启动的 scrcpy 在断开或关闭时释放。如果模块已加载但缺少 video42，请检查内核模块配置，不要盲目卸载占用中的模块。

### OBS 输出

在界面点击「OBS 透明源」，在 OBS 新增浏览器源，地址：

```text
http://127.0.0.1:18769/
```

宽高应等于软件显示的当前真实渲染分辨率，帧率可使用 30 FPS，保持透明 CSS。默认自动分辨率基于目录命名惯例：普通 768、`Bust-*` 1536、`Full-*` 2048；也可手动选择。若画面模糊，宜在 OBS 缩小高分辨率源，而非先用低分辨率渲染再放大。高分辨率原始 RGBA 传输需较多本机内存带宽和 GPU/CPU 资源。

浏览器源仅绑定 IPv4 回环地址，传输已渲染角色，不传摄像头画面。端口占用时更换/关闭旧实例；关闭输出或退出应用即停止。也可以使用「OBS 角色窗口」绿幕方案。Linux OBS 浏览器源如出现空白，可检查 CEF 硬件加速、端口及页面刷新设置。

### 本地设置

优先遵循 XDG_CONFIG_HOME；Linux 默认 `~/.config/live2d-facecapture/`，Windows 默认 `%LOCALAPPDATA%\live2d-facecapture\`。模型历史、待机状态、条件参数固定、渲染质量、画面旋转分别保存为 JSON。自然脸/视线校准为当前采集会话状态，重新开启设备后重新校准。软件仅在用户明确按下按钮后启动摄像头/手机桥接或 OBS HTTP 服务。

## 代码结构

```text
main.py                  CLI 入口和模式分派
start.sh                 Linux 启动脚本
facecapture/
  gui.py                 Qt 主窗口、状态协调、UI 定时器
  widgets.py             角色画布、参数仪表、拖动缩放
  detector.py            MediaPipe 检测与面部特征提取
  sample.py              结构化面部特征
  tracking.py            新鲜帧、追踪状态与校准收集
  mapping.py             滤波、镜像、校准、参数映射
  parameter_locks.py     条件固定、滞回、平滑过渡
  idle.py                待机和失跟/恢复融合
  idle_profile.py        待机配置读取与校验
  idle_dialog.py         待机设置界面
  lock_dialog.py         参数固定界面
  mouth_presets.py       A/I/U/E/O 合成姿态
  workers.py             采集与渲染子进程、IPC / 共享内存
  render.py              Cubism 运行时适配、原生参数限制
  surface.py             EGL / pygame OpenGL 离屏表面（MIT）
  render_quality.py      渲染尺寸配置
  obs_source.py          本机透明 RGBA HTTP 源
  phone.py               scrcpy/adb/v4l2loopback 进程管理
  assets.py              模型引用校验与依赖检查
  diagnostics.py         无摄像头自检
  model_history.py       模型候选及历史
  camera_preferences.py  摄像头画面方向记忆
  platform_support.py    平台适配、设备编号和配置目录
tests/                   合成数据及单元/集成测试
docs/ARCHITECTURE.md      数据流、模块边界与扩展指南
```

详细架构见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 测试

在已激活的独立 Python 环境中运行（不打开真实相机、不使用账号、不要求角色或检测权重；需要软件 OpenGL/EGL）：

```bash
cfg=$(mktemp -d)
XDG_CONFIG_HOME="$cfg" LIVE2D_PYTHON="$(command -v python)" \
  QT_QPA_PLATFORM=offscreen LIBGL_ALWAYS_SOFTWARE=1 \
  python -B -m unittest discover -v
```

测试包括纯参数映射、校准、失跟、眨眼、独立嘴角、待机、固定条件、记忆、模型引用安全、模拟手机子进程控制、Qt 离屏窗口、进程通信、GL 色块合成渲染和本地 OBS 透明帧。真实运行时和本地权重另用上述自检命令验证，真人追踪由使用者主动开启。当前 Linux 环境 87 项测试均通过，包含 Windows 平台行为的模拟测试；Windows 原生渲染与实际摄像头仍待实机验证。

## 许可与声明

本项目原创部分采用 [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE)（见[许可证上游](https://github.com/the-shop/mitnc/blob/main/versions/MITNC-1.0/LICENSE)）。NC 在此表示 NO CLAUDE，不是 NonCommercial；本许可包含针对 Anthropic 及相关排除方的条款，属于 source-available，而非 OSI 认可的开源许可证。

改编自 [Live2D-Debugger](https://github.com/Super-Hercules/Live2D-Debugger) 的 OpenGL 表面代码 `facecapture/surface.py` 保留独立 MIT 许可（[LICENSE.Live2D-Debugger](LICENSE.Live2D-Debugger)）。第三方依赖、Cubism Core 和模型权重各有独立许可；详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。不要将本仓库的许可证应用于这些第三方材料。
