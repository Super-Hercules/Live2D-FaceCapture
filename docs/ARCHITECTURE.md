# 架构与扩展说明

简体中文 | [English](ARCHITECTURE.en.md)

## 设计目标

本地摄像头驱动 Cubism 角色。GUI 与检测、渲染分离，模型文件只读，按已支持的参数 ID 驱动。独立子进程隔离设备阻塞、检测器和 GL 上下文；不依赖第三方在线 API。发布版由原本的 PyQt6 工程迁移到 PySide6，将私有模型目录、运行环境与硬件品牌假设移出应用逻辑。

## 运行时数据流

```text
USB/V4L2 摄像头
    │ (可选：scrcpy Android camera → v4l2loopback)
    ▼
Capture worker (独立进程)
  workers.capture → detector.Detector → sample.Sample
    │  带时间戳的特征、最新有效样本；不向 UI 发送摄像头原始帧
    ▼ IPC Pipe
Qt 主进程 (gui.Window)
  tracking.Tracker → mapping.Mapper → native_width
    → parameter_locks.ConditionalLocks
    → idle.IdleAnimator / mouth_presets (按当前模式融合)
    │  目标值 + dt
    ▼ IPC Pipe
Render worker (独立进程)
  render.Renderer → Rig（真实参数范围/物理）→ Surface (EGL / pygame)
    │  共享内存 RGBA 与原生参数读回
    ▼
Qt 预览画布 widgets.Stage ── 独立绿幕 OBS 窗口
    └─ obs_source.ObsSource ── 127.0.0.1 浏览器源
```

配置 JSON 位于 XDG 配置目录，成功加载后才登记模型历史。选择本地模型时 `assets.inspect_model` 核对 MOC3 魔数、纹理和引用，拒绝绝对路径、越界路径等。原生运行时保有参数 ID 和上下界的最终解释权。

## 主要边界

| 模块 | 职责与修改入口 |
| --- | --- |
| `detector.py`, `sample.py` | 计算姿态、虹膜、眼部与口部特征，检测器适配不依赖 Cubism |
| `tracking.py`, `mapping.py` | 接收新鲜的时间戳特征，运行校准与滤波，将特征变为规范参数；模型原生口宽中性值单独适配 |
| `parameter_locks.py` | 根据未修改的校准输入评估条件；在原生范围内平滑固定/释放，各规则不互相反馈 |
| `idle.py`, `mouth_presets.py` | 主动待机/失跟恢复与合成表情预览；不启动 SDK 的自动表演覆盖输入 |
| `render.py`, `surface.py` | 单独 GL 上下文、RGBA 帧缓冲、参数写入与读回、物理、真实像素输出 |
| `workers.py` | spawn 子进程、Pipe 和单帧共享缓存；由主进程轮询、请求和回收子进程 |
| `gui.py`, `widgets.py` | 组织状态、参数控件、画布和用户控制。设备仅由用户按钮开启 |
| `phone.py` | Linux 专用 loopback 设备元数据检查、QProcess 启停、权限显式交互；Windows 禁用该桥接 |
| `platform_support.py` | 平台识别、摄像头编号、图形会话与配置目录策略；不开启设备 |
| `obs_source.py` | 只发布已渲染的 RGBA，回环 HTTP，帧序号、过期清除、Host/Origin 检查 |
| 各 `*_profile`、`*_preferences`、`model_history`、`render_quality` | 本地配置校验、原子写入、默认值与复位 |

## 追踪与渲染约束

- 规范面捕通道见 `mapping.NEUTRAL`；运行时匹配带或不带 Param 前缀的 ID。可选唇部缺失不阻止其他参数工作。标准 19 路不意味着所有 Cubism 模型均实现这些自由度。
- 每帧模型先停止已有自动动作的干扰，依照真实原生参数范围写入。仅在模型有物理且运行时提供 UpdatePhysics 时更新物理。先使用合成表情检查，再由使用者实时试用。
- 待机是状态与时间插值产生的表演，当前项目不是独立人体/手指追踪系统。全身模型依旧主要由面部输入和身体次级待机参数驱动。
- 预览与 OBS 窗口共享角色帧；浏览器输出采用直 alpha RGBA（显示用的 premultiplied alpha在传输前转换），为用户提供透明颜色正确的输出。传输未压缩数据；例如 2048² 每帧约 16 MiB。

## 扩展验证

新增一个参数时，从 Sample/Detector 特征、Mapper 目标和模型运行时 ID 对应关系依次验证；补对应的单位测试、合成输入行为或渲染读回。不要修改不相关的已绑定角色素材。捕获设备与模拟设备分开验证。原生渲染与实际直播测试分开记录。不在测试中打开用户设备或向远端传输帧。
