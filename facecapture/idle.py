"""Procedural standby, independent of live face mapping and SDK motion playback."""
from math import cos, sin, tau

from .mapping import NEUTRAL
from .idle_profile import IdleProfile

LOSS_DELAY = .65
FADE = .40
# Offset from each model's native defaults; optional when a rig lacks the IDs.
SECONDARY = ("ParamBreath", "ParamBodyAngleX", "ParamBodyAngleY", "ParamBodyAngleZ")


def smooth(value):
    x = min(1., max(0., value))
    return x*x*(3.-2.*x)


def standby(t, profile=None, width_neutral=0., specs=None):
    """Small asynchronous motions, with full independent eye opening at rest."""
    profile = profile or IdleProfile()
    pose = {**NEUTRAL, "ParamMouthWidth": width_neutral, **profile.pose}
    motion_t = t * profile.motion_speed
    breath = (1.-cos(tau*t/profile.breath_period)) / 2. * profile.breath_strength
    yaw = profile.head_sway*2.7*sin(tau*motion_t/12.7)
    pitch = profile.head_sway*(.9*sin(tau*motion_t/7.9) + .55*breath)
    roll = profile.head_sway*1.8*sin(tau*motion_t/10.3)
    # Vary the interval instead of blinking once per breath.
    phase = (t * profile.blink_rate) % 19.3
    blink = 1.
    for start in (2.4, 6.7, 11.8, 12.3, 16.9):
        d = phase-start
        if 0. <= d < .085:
            blink = 1.-smooth(d/.085)
        elif .085 <= d < .115:
            blink = 0.
        elif .115 <= d < .265:
            blink = smooth((d-.115)/.15)
    for key, delta in {"ParamAngleX":yaw, "ParamAngleY":pitch, "ParamAngleZ":roll,
            "ParamEyeBallX": -.10*profile.gaze_sway*sin(tau*motion_t/12.7),
            "ParamEyeBallY": .06*profile.gaze_sway*sin(tau*motion_t/7.9)}.items():
        pose[key] += delta
    pose["ParamEyeLOpen"] *= blink
    pose["ParamEyeROpen"] *= blink
    pose.update({"ParamBreath": .65*breath,
                 "ParamBodyAngleX": .8*profile.body_sway*sin(tau*motion_t/12.7),
                 "ParamBodyAngleY": .65*profile.body_sway*breath,
                 "ParamBodyAngleZ": .55*profile.body_sway*sin(tau*motion_t/10.3)})
    if specs is not None:
        for key, spec in specs.items():
            if key in pose:
                pose[key] = spec.clamp(pose[key])
    return pose


class IdleAnimator:
    def __init__(self):
        self.mode = None
        self.last_seen = None
        self.started = None
        self.previous = None
        self.anchor = None

    def step(self, live, now, *, camera, face, enabled=True, reference=False, width_neutral=0., profile=None, specs=None):
        # Use the existing mapper's live outputs verbatim once standby has faded.
        if face:
            self.last_seen = now
        if not camera:
            self.last_seen = None
        lost = self.last_seen is None or now-self.last_seen >= LOSS_DELAY
        idle = enabled and not reference and (not camera or (not face and lost))
        mode = "reference" if reference else "idle" if idle else "live"
        if mode != self.mode:
            self.anchor = self.previous
            self.started = now
            self.mode = mode
        target = standby(now-self.started, profile, width_neutral, specs) if idle else dict(live)
        for key in SECONDARY:
            target.setdefault(key, 0.)
        # Explicit expression preview must remain an exact reference pose.
        weight = 1. if reference or self.anchor is None else smooth((now-self.started)/FADE)
        if weight < 1.:
            target = {k: self.anchor.get(k, v)*(1.-weight)+v*weight for k,v in target.items()}
        self.previous = target
        self.is_idle = idle
        return target.copy()
