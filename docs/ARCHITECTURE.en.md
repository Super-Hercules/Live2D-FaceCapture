# Architecture and extension guide

[简体中文](ARCHITECTURE.md) | English

## Design goals

Drive a Cubism avatar using local camera input. Keep the GUI independent of detection and rendering, treat model files as read-only, and drive only supported parameter IDs. Separate child processes isolate device blocking, detection, and GL contexts. The release uses PySide6 rather than PyQt6 and removes private model paths, host-specific runtime paths, and hardware-brand assumptions.

## Runtime data flow

```text
USB/V4L2 camera
    │ (optional: scrcpy Android camera → v4l2loopback)
    ▼
Capture worker (separate process)
  workers.capture → detector.Detector → sample.Sample
    │ Timestamped features, latest valid sample; no raw camera frames sent to UI
    ▼ IPC Pipe
Qt main process (gui.Window)
  tracking.Tracker → mapping.Mapper → native_width
    → parameter_locks.ConditionalLocks
    → idle.IdleAnimator / mouth_presets (blend according to mode)
    │ Target values + dt
    ▼ IPC Pipe
Render worker (separate process)
  render.Renderer → Rig (native bounds/physics) → Surface (EGL / pygame)
    │ Shared-memory RGBA and native parameter readback
    ▼
Qt preview widget widgets.Stage ── Dedicated green-screen OBS window
    └─ obs_source.ObsSource ── 127.0.0.1 browser source
```

Configuration JSON is stored in the XDG configuration directory. History is updated only after successful loading. `assets.inspect_model` verifies the MOC3 header, textures, and references, rejecting absolute and out-of-directory references. The native runtime is authoritative for parameter IDs and limits.

## Module boundaries

| Module | Responsibility |
| --- | --- |
| `detector.py`, `sample.py` | Compute pose, iris, eye, and mouth features without depending on Cubism. |
| `tracking.py`, `mapping.py` | Consume fresh timestamped features, calibrate and smooth them, map to canonical parameters, and account for model-native neutral mouth width. |
| `parameter_locks.py` | Evaluate conditions against unmodified calibrated input; transition smoothly within native bounds without cross-rule feedback. |
| `idle.py`, `mouth_presets.py` | Idle and tracking-loss recovery, plus synthetic expression previews; do not let SDK auto-performance override input. |
| `render.py`, `surface.py` | Separate GL context, RGBA framebuffer, parameter write/readback, physics, and real pixels. |
| `workers.py` | Spawn subprocesses, Pipe and single-frame shared buffers; the main process polls, requests and reaps workers. |
| `gui.py`, `widgets.py` | Coordinate state, parameter controls, canvas, and user interactions. Devices start only through explicit buttons. |
| `phone.py` | Linux-only loopback metadata checks, QProcess lifecycle, explicit authorization; disabled on Windows. |
| `platform_support.py` | Platform detection, camera indices, graphical session and configuration paths; no device access. |
| `obs_source.py` | Publish rendered RGBA only through loopback HTTP, with frame sequence, expiry clearing and Host/Origin checks. |
| `*_profile`, `*_preferences`, `model_history`, `render_quality` | Validate local settings, atomically write configuration, provide defaults and resets. |

## Tracking and rendering constraints

- Canonical channels are defined in `mapping.NEUTRAL`. The runtime matches IDs with or without the Param prefix. Missing optional lip channels do not prevent other parameters from working; not every Cubism model supports all 19 channels.
- Existing automatic motion is stopped on model setup to avoid interference. Write values within the model's own ranges, and update physics only when the model provides physics and the runtime supports UpdatePhysics. Check synthetic expressions first, then let the user try live tracking.
- Idle motion uses state and time-based interpolation. This is not an independent whole-body or finger tracking system. Full-body avatars still primarily use face input and secondary idle parameters.
- Preview and OBS windows share avatar frames. Browser output converts premultiplied alpha to straight RGBA before transmission. Frames are uncompressed: a 2048² frame is approximately 16 MiB.

## Extension and verification

When adding a parameter, verify the Sample/Detector feature, Mapper target, and runtime ID relationship in sequence. Add a relevant unit test, synthetic behavior test, or render-readback check. Avoid modifying unrelated, already-rigged avatars. Verify simulated input separately from real capture devices. Record native rendering checks and live streaming tests separately. Tests must not open user devices or send frames to remote services.
