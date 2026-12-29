# Live2D FaceCapture

[简体中文](README.md) | English

> **AIGC disclosure:** This project was developed and iterated with assistance from **Dot Teacher 和 GPT 6.3-Astra**, alongside human testing, selection, and feedback. It is not an official Live2D product. AI assistance does not change third-party licensing obligations.

A local Live2D facial tracking, avatar preview, and OBS output application for Linux and Windows (experimental). It uses MediaPipe Face Landmarker to extract facial features from a regular webcam or an Android phone's front camera and drive a user-provided Cubism 3 model. No cloud face-tracking service is required.

[License](LICENSE) · [Architecture](docs/ARCHITECTURE.en.md) · [Third-party notices](THIRD_PARTY_NOTICES.en.md)

## Features

- Import local models, recall the 20 most recently loaded models, and optionally supply a model catalog. Original model files are not modified.
- Tracking for head pose, independent blinking, gaze, eyebrows, mouth opening, smiling, mouth width and rounding, jaw, independent upper/lower lips, and mouth corners. Values are bounded by the model's native parameter ranges; missing parameters are skipped.
- Neutral-face calibration, mirroring, four camera rotations, and expression, iris, and adaptive vertical gaze modes, with separate upward and downward calibration.
- Synthetic vowel pose previews, customizable natural idle behavior, smooth tracking-loss recovery, conditional parameter locks with hysteresis, persistent settings, and reset controls.
- Drag to move, scroll to zoom, reset the view, and select an independent render resolution of 768, 1536, 2048, or 3072 pixels.
- USB phone camera integration through scrcpy and V4L2 loopback on Linux; ordinary cameras and installed virtual cameras on Windows.
- Transparent OBS browser source or a dedicated green-screen avatar window. Camera frames are not uploaded to external services.

## Requirements

Validated on Arch Linux x86_64, CPython 3.12, PySide6/Qt 6, and desktop OpenGL through EGL. Windows x86-64 has platform-specific adapters, successful dependency resolution, and simulated regression tests for pygame-ce/WGL and MSMF/DirectShow. Actual Windows graphics and camera operation have not been tested on a Windows machine. macOS is not currently supported.

See [requirements.txt](requirements.txt) for Python dependencies and [requirements-tested.txt](requirements-tested.txt) for tested versions. This repository distributes project source code and synthetic tests only. It does not include Live2D models, proprietary Cubism Core binaries, Face Landmarker weights, camera recordings, or third-party binaries.

### 1. Install Python dependencies

On Linux, run from the repository root with Python 3.12 (you may also create an equivalent virtual environment using uv):

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Dependencies include PySide6-Essentials (Qt Widgets), NumPy, OpenCV contrib, MediaPipe, and PyOpenGL. MediaPipe already depends on OpenCV contrib; do not install multiple wheels that provide the same cv2 module in one environment.

Desktop OpenGL drivers and Qt platform plugins are required. EGL is recommended on Linux; the optional pygame-ce backend requires `pygame-ce` separately. On Windows, requirements.txt automatically includes pygame-ce for WGL; Linux EGL/V4L2 is not required.

### 2. Prepare authorized assets and the Cubism runtime

- **Live2D runtime:** Obtain an authorized [live2d-py](https://github.com/EasyLive2D/live2d-py) 1.1.1-compatible runtime. Your Python interpreter must be able to import the top-level `live2d` module and access its `init`, `glInit`, `Model`, `clearBuffer`, and `dispose` APIs. If stored separately, set `LIVE2D_RUNTIME` to the directory containing the importable module. The Python ABI, OS, and CPU architecture must match. See the [Live2D SDK licensing terms](https://www.live2d.com/en/sdk/license/) for Cubism Core and publication requirements.
- **Face detection model:** Obtain the full `face_landmarker.task` package (landmarks, blendshapes, and transformation matrices) from the [official MediaPipe Face Landmarker model page](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker#models). The weights are not redistributed here; follow the applicable model card and license. Place the file at `models/face_landmarker.task` or pass its path using `--task`.
- **Avatar assets:** Prepare a `*.model3.json` you have permission to use, along with its MOC3 file, textures, and other referenced assets. References must be relative paths contained within the model directory; remote downloads and path traversal are unsupported. Import the model through the GUI if preferred.

### 3. Check and launch on Linux

```bash
# Omit this line if live2d is already installed in the virtual environment.
export LIVE2D_RUNTIME=/path/to/authorized-live2d-runtime
export LIVE2D_GL=egl

./start.sh --model /path/to/avatar.model3.json --task /path/to/face_landmarker.task --doctor
./start.sh --model /path/to/avatar.model3.json --check
./start.sh --model /path/to/avatar.model3.json --task /path/to/face_landmarker.task
```

`--doctor` checks dependencies, the local weight file (including its SHA-256), and model references. `--check` uses synthetic expressions to validate native parameter writes, rendering, and pixel changes. Neither command opens a camera. If no model is specified, use **打开其他模型** (Open another model) in the GUI or place a default model at `models/default/portrait.model3.json`.

The launcher also accepts `--default-model`, repeatable `--catalog-model`, and a custom interpreter via `LIVE2D_PYTHON`. It prefers an explicitly selected interpreter or activated environment. You can also run `python main.py` directly with the same arguments.

### 4. Windows (experimental): run main.py directly

Install 64-bit Python 3.12 and run in PowerShell from the repository root. Calling the virtual environment interpreter directly avoids changing the execution policy:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# Select an authorized Windows x64 runtime after reviewing its terms,
# for example, the official PyPI release of live2d-py 1.1.1:
.\.venv\Scripts\python.exe -m pip install live2d-py==1.1.1

$env:LIVE2D_GL = "pygame"
.\.venv\Scripts\python.exe main.py --model "C:\Models\avatar.model3.json" --task "C:\Models\face_landmarker.task" --doctor
.\.venv\Scripts\python.exe main.py --model "C:\Models\avatar.model3.json" --check
.\.venv\Scripts\python.exe main.py --model "C:\Models\avatar.model3.json" --task "C:\Models\face_landmarker.task"
```

[MediaPipe 0.10.32](https://pypi.org/project/mediapipe/0.10.32/) and [live2d-py 1.1.1](https://pypi.org/project/live2d-py/1.1.1/) provide Windows x64 wheels. Alternatively, use `LIVE2D_RUNTIME` for an authorized Windows-compatible runtime directory; Linux .so files and virtual environments are not portable to Windows. The current requirements resolve for Windows x64. If DLL loading fails, check runtime compatibility, Python and CPU architecture, graphics drivers, and the official Visual C++ runtime requirements. No DISPLAY variable is needed. Cameras use numeric indices, with MSMF preferred and DirectShow attempted if opening fails. To select one backend explicitly, set `$env:LIVE2D_CAMERA_BACKEND = "msmf"` or `"dshow"`; device indices can differ between backends.

## Usage

1. Import an avatar, confirm that it has loaded, and select the correct Linux `/dev/videoN` or Windows camera index, and camera rotation.
2. Click **启动摄像头** (Start camera). Face your usual streaming direction and perform **自然脸校准** (Neutral-face calibration). Adjust mirroring and gains.
3. If gaze tracking is off, use iris or adaptive gaze mode. Keep your head still and calibrate upward and downward gaze separately. Recalibrate after moving the phone or changing its angle.
4. Configure mouth poses, idle behavior, and parameter locks as appropriate for your model. Synthetic vowel poses can be previewed with the camera stopped. No speech recognition or audio capture is performed.

### Android USB phone camera (Linux)

Windows does not use the built-in V4L2 bridge. Select an already installed Windows virtual camera by index instead.

You need a camera-capable version of [scrcpy](https://github.com/Genymobile/scrcpy), adb, [v4l2loopback](https://github.com/v4l2loopback/v4l2loopback), and the relevant kernel module. Authorize USB debugging on your phone, then click **连接手机摄像头** (Connect phone camera).

The program sends front-camera video at 1280×720 / 30 FPS through the dedicated `/dev/video42` node, without a video playback window or audio capture. If the node is missing, the program can request system polkit authorization to load the module. Alternatively, initialize it manually:

```bash
sudo modprobe v4l2loopback video_nr=42 card_label='Live2D Phone Camera' exclusive_caps=1
```

The legacy `OnePlus Camera` label is also accepted. The application will not take over another camera or a loopback device with an unrelated label. Existing compatible external streams are reused without terminating their producer. scrcpy processes started by this application are released on disconnect or exit. If the module is already loaded without video42, review the kernel module configuration rather than unloading a module that may be in use.

### OBS output

Click **OBS 透明源** (OBS transparent source), then add an OBS browser source with this URL:

```text
http://127.0.0.1:18769/
```

Set its width and height to the actual rendering resolution shown in the application, use 30 FPS, and keep the background CSS transparent. The automatic resolution follows directory naming conventions: 768 for ordinary models, 1536 for `Bust-*`, and 2048 for `Full-*`. You can also set the resolution manually. For sharper results, render a larger source and scale it down in OBS instead of enlarging a low-resolution render. Uncompressed high-resolution RGBA requires local memory bandwidth and GPU/CPU resources.

The browser source binds exclusively to IPv4 loopback and delivers rendered avatar frames, not camera video. Close a conflicting instance if the port is occupied. Closing the source or exiting the app stops the server. The **OBS 角色窗口** (OBS avatar window) provides a green-screen alternative. If the Linux OBS browser source is blank, check CEF hardware acceleration, the port, and page refresh settings.

### Local settings

Settings honor XDG_CONFIG_HOME, defaulting to `~/.config/live2d-facecapture/` on Linux and `%LOCALAPPDATA%\live2d-facecapture\` on Windows. Model history, idle profiles, conditional parameter locks, render quality, and camera rotation are stored in separate JSON files. Neutral-face and gaze calibration apply to the current capture session; recalibrate when restarting capture. The camera, phone bridge, and OBS HTTP server are started only by explicit user actions.

## Project structure

```text
main.py                  CLI entry point and mode dispatch
start.sh                 Linux launcher
facecapture/
  gui.py                 Qt main window, state coordination, UI timer
  widgets.py             Avatar canvas, parameter meters, pan and zoom
  detector.py            MediaPipe detection and facial features
  sample.py              Structured facial features
  tracking.py            Sample freshness, tracking state, calibration collection
  mapping.py             Smoothing, mirroring, calibration, parameter mapping
  parameter_locks.py     Conditional locks, hysteresis, smooth transitions
  idle.py                Idle motion and tracking-loss recovery
  idle_profile.py        Idle configuration and validation
  idle_dialog.py         Idle settings dialog
  lock_dialog.py         Parameter lock dialog
  mouth_presets.py       Synthetic A/I/U/E/O poses
  workers.py             Capture/render subprocesses, IPC and shared memory
  render.py              Cubism runtime adapter and native parameter limits
  surface.py             EGL / pygame offscreen surface (MIT)
  render_quality.py      Render resolution settings
  obs_source.py          Local transparent RGBA HTTP source
  phone.py               scrcpy/adb/v4l2loopback process management
  assets.py              Model reference and dependency validation
  diagnostics.py         Camera-free diagnostics
  model_history.py       Model catalog and recent history
  camera_preferences.py  Camera orientation persistence
  platform_support.py    Platform adapters, camera indices and settings directory
tests/                   Synthetic unit and integration tests
docs/ARCHITECTURE.en.md   Data flow, boundaries and extension guide
```

See [Architecture](docs/ARCHITECTURE.en.md) for the detailed data flow and module boundaries.

## Testing

Run in an activated, isolated Python environment. The suite does not need a real camera, accounts, an avatar, or detector weights; software OpenGL/EGL is required.

```bash
cfg=$(mktemp -d)
XDG_CONFIG_HOME="$cfg" LIVE2D_PYTHON="$(command -v python)" \
  QT_QPA_PLATFORM=offscreen LIBGL_ALWAYS_SOFTWARE=1 \
  python -B -m unittest discover -v
```

The suite covers parameter mapping, calibration, tracking loss, blinking, independent mouth corners, idle behavior, conditional locks, settings persistence, safe model references, simulated phone process control, offscreen Qt windows, IPC, synthetic GL rendering, and the transparent OBS source. All 87 automated tests passed in the tested Linux CPython 3.12 environment, including simulated Windows platform behaviors. Actual Windows native graphics and camera testing remains outstanding. Use the diagnostics above to verify authorized native runtime and detector assets separately. Live camera testing must be initiated by the user.

## License and acknowledgments

The original portions of this project are licensed under the [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE); see the [upstream license](https://github.com/the-shop/mitnc/blob/main/versions/MITNC-1.0/LICENSE). NC means NO CLAUDE, not NonCommercial. This license contains exclusions concerning Anthropic and related excluded parties. It is source-available, not an OSI-approved open-source license.

The OpenGL surface code in `facecapture/surface.py` is adapted from [Live2D-Debugger](https://github.com/Super-Hercules/Live2D-Debugger) and retains its separate [MIT license](LICENSE.Live2D-Debugger). Third-party dependencies, Cubism Core, and model weights remain governed by their own terms. See [Third-party notices](THIRD_PARTY_NOTICES.en.md).
