"""Time-based tracking and calibration independent of detector and Qt frame rates."""
from .mapping import AUTO_LABELS, Mapper, Settings
from .sample import Sample

STALE = .25
CALIBRATION_FRAMES = 15
GAZE_PREPARE_SECONDS = .7


class Tracker:
    def __init__(self, settings=Settings()):
        self.mapper = Mapper(settings)
        self.stamp = None
        self.latest = None
        self.batch = None
        self.calibrated = False
        self.gaze_direction = None
        self.gaze_ready_after = None
        self.gaze_calibrated = set()
        self.gaze_feedback = ""

    def current(self, now):
        if self.stamp is not None and now - self.stamp <= STALE:
            return self.latest
        return None

    def calibrate(self):
        self.batch = []
        self.gaze_direction = None
        self.gaze_ready_after = None
        self.gaze_feedback = ""

    def calibrate_gaze(self, direction: int, now: float):
        if not self.calibrated or self.batch is not None or direction not in (-1, 1):
            raise ValueError("请先完成自然脸校准")
        self.batch = []
        self.gaze_direction = direction
        self.gaze_ready_after = now + GAZE_PREPARE_SECONDS
        self.gaze_feedback = ""

    def feed(self, stamp: float, sample: Sample | None):
        # Only count distinct detector results, never repeated GUI ticks.
        if self.stamp is not None and stamp <= self.stamp:
            return
        if self.batch is not None:
            if self.stamp is not None and stamp - self.stamp > STALE:
                self.batch.clear()
            if sample is None or not self.mapper.gaze_available(sample):
                self.batch.clear()
            elif self.gaze_ready_after is None or stamp >= self.gaze_ready_after:
                self.batch.append(sample)
                if len(self.batch) == CALIBRATION_FRAMES:
                    if self.gaze_direction is None:
                        self.mapper.calibrate(self.batch)
                        self.calibrated = True
                        self.gaze_calibrated.clear()
                    else:
                        direction = self.gaze_direction
                        name = "向上" if direction == 1 else "向下"
                        try:
                            self.mapper.calibrate_gaze_y(direction, self.batch)
                        except ValueError as exc:
                            self.gaze_feedback = f"{name}校准未更新：{exc}"
                        else:
                            self.gaze_calibrated.add(direction)
                            self.gaze_feedback = f"{name}视线已校准"
                            key=self.mapper.auto_sources.get(direction)
                            if self.mapper.gaze_source=="auto" and key:
                                self.gaze_feedback += f"（{AUTO_LABELS[key]}）"
                    self.batch = None
                    self.gaze_direction = None
                    self.gaze_ready_after = None
        self.stamp, self.latest = stamp, sample

    def step(self, now):
        return self.mapper.step(self.current(now), now)
