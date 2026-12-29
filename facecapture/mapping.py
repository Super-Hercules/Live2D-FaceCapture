"""Calibrated facial features -> standard Cubism targets (no SDK or camera)."""
from dataclasses import dataclass, fields
from math import copysign, expm1, isfinite
from statistics import median

from .sample import Sample


NEUTRAL = {
    "ParamAngleX": 0., "ParamAngleY": 0., "ParamAngleZ": 0.,
    "ParamEyeLOpen": 1., "ParamEyeROpen": 1.,
    "ParamEyeBallX": 0., "ParamEyeBallY": 0.,
    "ParamBrowLY": 0., "ParamBrowRY": 0.,
    "ParamMouthOpenY": 0., "ParamMouthForm": 0., "ParamMouthWidth": 0.,
    "ParamMouthRound": 0., "ParamJawOpen": 0.,
    "ParamLipUpper": 0., "ParamLipLower": 0.,
    "ParamMouthCornerL": 0., "ParamMouthCornerR": 0., "ParamMouthPucker": 0.,
}
OPTIONAL_LIPS = {"ParamLipUpper", "ParamLipLower", "ParamMouthCornerL", "ParamMouthCornerR", "ParamMouthPucker"}
FEATURES = tuple(field.name for field in fields(Sample))
HOLD = 0.10
GAZE_DEAD = .045
GAZE_DEFAULT_SPAN = .8
GAZE_MIN_SPAN = .035

AUTO_LABELS = {"iris_gaze_y":"双眼虹膜", "iris_r_y":"右眼虹膜", "iris_l_y":"左眼虹膜",
               "lid_r_y":"右眼眼睑", "lid_l_y":"左眼眼睑", "gaze_y":"表情"}
AUTO_VALID = {"iris_gaze_y":"iris_valid", "iris_r_y":"iris_r_valid", "iris_l_y":"iris_l_valid",
              "lid_r_y":"lid_r_valid", "lid_l_y":"lid_l_valid"}


def gaze_candidates(s):
    if s is None or min(s.blink_l,s.blink_r)>=.8:
        return {}
    return {key:getattr(s,key) for key in AUTO_LABELS
            if key not in AUTO_VALID or getattr(s,AUTO_VALID[key])>=.5}


@dataclass(frozen=True)
class Settings:
    mirror: bool = False
    gains: tuple[float, float, float] = (0.45, 0.8, 0.8)
    invert: tuple[bool, bool, bool] = (False, False, False)


def native_width(targets, specs):
    """Use model-native neutral for live width while keeping manual reference poses absolute."""
    key = "ParamMouthWidth"
    p = specs.get(key)
    if p is None:
        return targets
    value = min(1., max(-1., targets[key]))
    span = p.high - p.default if value >= 0 else p.default - p.low
    return {**targets, key: p.default + value * span}


def _valid(sample: Sample) -> bool:
    return all(isfinite(getattr(sample, name)) for name in FEATURES)


def _signed(value: float, dead: float, span: float = 1.) -> float:
    """Continuous dead zone; reach ±1 at ±span."""
    return copysign(min(1., max(0., abs(value) - dead) / (span - dead)), value)


def _positive(value: float, dead: float, span: float) -> float:
    return max(0., _signed(value, dead, span))


class Mapper:
    def __init__(self, settings: Settings = Settings()):
        self.settings = settings
        self._baseline = Sample()
        self.gaze_y_spans = {-1: GAZE_DEFAULT_SPAN, 1: GAZE_DEFAULT_SPAN}
        self._values = NEUTRAL.copy()
        self.gaze_y_dead = {-1: GAZE_DEAD, 1: GAZE_DEAD}
        self.gaze_noise = 0.
        self.gaze_source = "blend"
        self.auto_baseline = {}
        self.auto_noise = {}
        self.auto_sources = {-1: None, 1: None}
        self._last_tick = self._last_seen = None

    def gaze_available(self, sample):
        if self.gaze_source == "auto":
            return bool(gaze_candidates(sample))
        return sample is not None and (self.gaze_source != "iris" or sample.iris_valid >= .5)

    def gaze_delta(self, sample):
        key = "iris_gaze_y" if self.gaze_source == "iris" else "gaze_y"
        return getattr(sample,key) - getattr(self._baseline,key)

    def auto_deltas(self, sample):
        return {k:v-self.auto_baseline[k] for k,v in gaze_candidates(sample).items()
                if k in self.auto_baseline}

    def gaze_readout(self, sample):
        if self.gaze_source != "auto":
            return f"视线变化 {self.gaze_delta(sample):+.3f}"
        d=self.auto_deltas(sample)
        return " · ".join(f"{AUTO_LABELS[k]} {d[k]:+.3f}" for k in AUTO_LABELS if k in d) or "暂无有效视线"

    def auto_vertical(self, sample):
        d=self.auto_deltas(sample)
        if not d:
            return self._values["ParamEyeBallY"]
        result=[]
        for direction in (-1,1):
            key=self.auto_sources[direction]
            if key is None:
                key="iris_gaze_y" if "iris_gaze_y" in d else "gaze_y"
            if key in d:
                result.append(direction*_positive(direction*d[key],self.gaze_y_dead[direction],self.gaze_y_spans[direction]))
        if not result:
            return self._values["ParamEyeBallY"]
        # Opposing candidates can be noisy when a lid partially occludes the
        # iris. Cancel conflicting evidence instead of inventing movement.
        return sum(result)

    def calibrate(self, samples: list[Sample]) -> None:
        if not samples or not all(map(_valid, samples)):
            raise ValueError("校准需要有效的人脸样本")
        self._baseline = Sample(**{
            name: median(getattr(s, name) for s in samples) for name in FEATURES
        })
        # A new neutral face invalidates the previous directional endpoints.
        self.gaze_y_spans = {-1: GAZE_DEFAULT_SPAN, 1: GAZE_DEFAULT_SPAN}
        self.gaze_y_dead = {-1: GAZE_DEAD, 1: GAZE_DEAD}
        self.gaze_noise = median(abs(self.gaze_delta(s)) for s in samples)
        self.auto_baseline.clear()
        self.auto_noise.clear()
        self.auto_sources = {-1: None, 1: None}
        if self.gaze_source == "auto":
            rows=[gaze_candidates(s) for s in samples]
            for key in AUTO_LABELS:
                valid=[r[key] for r in rows if key in r]
                if len(valid) >= .8*len(rows):
                    center=median(valid)
                    self.auto_baseline[key]=center
                    self.auto_noise[key]=median(abs(v-center) for v in valid)

    def calibrate_gaze_y(self, direction: int, samples: list[Sample]) -> float:
        """Update only one vertical endpoint relative to the existing neutral gaze."""
        if direction not in (-1, 1) or not samples or not all(map(_valid, samples)):
            raise ValueError("需要有效的上视或下视样本")
        if self.gaze_source == "auto":
            # Calibrate gaze only, not motion of the entire head.
            if any(abs(median(getattr(s,k) for s in samples)-getattr(self._baseline,k))>5
                   for k in ("yaw","pitch","roll")):
                raise ValueError("头部角度变化过大，请保持自然脸时的头姿")
            rows=[self.auto_deltas(s) for s in samples]
            candidates=[]
            measured=[]
            for key in AUTO_LABELS:
                values=[r[key] for r in rows if key in r]
                if len(values)<.8*len(rows):
                    continue
                center=median(values)
                span=direction*center
                noise=max(self.auto_noise[key],median(abs(v-center) for v in values))
                measured.append(f"{AUTO_LABELS[key]} {center:+.3f}")
                if span>=max(GAZE_MIN_SPAN,5*noise):
                    # Larger stable dynamic range relative to noise is better.
                    candidates.append((span/max(.012,noise),key,span,noise))
            if not candidates:
                raise ValueError(("、".join(measured) or "暂无可靠虹膜或表情坐标")+"；变化不足，建议摄像头更接近视线高度")
            _,key,span,noise=max(candidates,key=lambda c:c[0])
            self.auto_sources[direction]=key
            self.gaze_y_spans[direction]=span
            self.gaze_y_dead[direction]=max(min(GAZE_DEAD,.30*span),1.5*noise)
            return span
        if not all(self.gaze_available(s) for s in samples):
            raise ValueError("虹膜数据不可用")
        values = [self.gaze_delta(s) for s in samples]
        center = median(values)
        span = direction * center
        noise = max(self.gaze_noise, median(abs(v-center) for v in values))
        required = max(GAZE_MIN_SPAN, 5*noise)
        if span < required:
            raise ValueError(f"实际变化 {center:+.3f}，需要{'+' if direction==1 else '−'}{required:.3f}；方向不符或变化不足")
        self.gaze_y_spans[direction] = span
        self.gaze_y_dead[direction] = max(min(GAZE_DEAD,.30*span),1.5*noise)
        return span

    def _targets(self, s: Sample) -> dict[str, float]:
        b = self._baseline
        cfg = self.settings
        flip = -1 if cfg.mirror else 1
        out = {}
        rotations = (flip * (s.yaw - b.yaw), s.pitch - b.pitch, flip * (s.roll - b.roll))
        for i, axis in enumerate("XYZ"):
            gain = cfg.gains[i] * (-1 if cfg.invert[i] else 1)
            limit = 10. if axis == "X" else 30.
            value = rotations[i]
            angle = copysign(max(0., abs(value) - 0.65), value) * gain
            out["ParamAngle" + axis] = min(limit, max(-limit, angle))

        # Subtract the baseline on the anatomical side before swapping channels.
        left, right = ("R", "L") if cfg.mirror else ("L", "R")
        out[f"ParamEye{left}Open"] = 1 - _positive(s.blink_l - b.blink_l, .04, .68)
        out[f"ParamEye{right}Open"] = 1 - _positive(s.blink_r - b.blink_r, .04, .68)
        out[f"ParamBrow{left}Y"] = _signed(s.brow_l - b.brow_l, .04, .65)
        out[f"ParamBrow{right}Y"] = _signed(s.brow_r - b.brow_r, .04, .65)
        out["ParamEyeBallX"] = flip * _signed(s.gaze_x - b.gaze_x, .045, .8)
        vertical = self.gaze_delta(s)
        side = 1 if vertical >= 0 else -1
        out["ParamEyeBallY"] = (_signed(vertical,self.gaze_y_dead[side],self.gaze_y_spans[side])
                                 if self.gaze_available(s) else self._values["ParamEyeBallY"])
        if self.gaze_source == "auto":
            out["ParamEyeBallY"] = self.auto_vertical(s)
        out["ParamMouthOpenY"] = _positive(s.opening - b.opening, .025, .42)
        out["ParamMouthForm"] = _signed(s.smile - b.smile, .04, .75)
        out["ParamMouthWidth"] = _signed(s.width - b.width, .015, .17)
        out["ParamMouthRound"] = _positive(s.roundness - b.roundness, .04, .75)
        out["ParamMouthPucker"] = _positive(s.pucker - b.pucker, .035, .60)
        out["ParamJawOpen"] = _positive(s.jaw - b.jaw, .035, .8)
        out["ParamLipUpper"] = _signed(s.lip_upper - b.lip_upper, .035, .52)
        out["ParamLipLower"] = _signed(s.lip_lower - b.lip_lower, .035, .52)
        # Symmetric smile is already driven by MouthForm. Apply only the
        # unilateral excess to the independent corner axes, avoiding double smile.
        dl, dr = s.smile_l - b.smile_l, s.smile_r - b.smile_r
        out[f"ParamMouthCorner{left}"] = _positive(dl - max(0., dr), .045, .60)
        out[f"ParamMouthCorner{right}"] = _positive(dr - max(0., dl), .045, .60)
        return out

    def step(self, sample: Sample | None, now: float) -> dict[str, float]:
        """Tick in monotonic seconds, holding short gaps and easing into reacquisition."""
        previous = self._last_tick if self._last_tick is not None else now - 1 / 60
        now = max(previous, now)
        self._last_tick = now
        lost = sample is None or not _valid(sample)
        if lost:
            if self._last_seen is None or now <= self._last_seen + HOLD:
                return self._values.copy()
            dt = now - max(previous, self._last_seen + HOLD)
            targets = NEUTRAL
        else:
            self._last_seen = now
            # A stalled render clock should not cause a jump on the first new frame.
            dt = min(now - previous, .05)
            targets = self._targets(sample)
        for key, target in targets.items():
            if lost:
                tau = .20
            elif key in ("ParamEyeLOpen", "ParamEyeROpen"):
                tau = .023
            elif key.startswith(("ParamMouth", "ParamJaw", "ParamLip")):
                tau = .045
            else:
                tau = .075
            self._values[key] += (target - self._values[key]) * -expm1(-dt / tau)
        return self._values.copy()
