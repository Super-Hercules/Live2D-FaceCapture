"""Normalized features passed between the detector and the mapper."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Sample:
    yaw: float = 0.0     # screen right, up, counterclockwise (degrees)
    pitch: float = 0.0
    roll: float = 0.0
    blink_l: float = 0.0  # subject's left and right
    blink_r: float = 0.0
    gaze_x: float = 0.0   # screen right, up
    gaze_y: float = 0.0
    iris_gaze_y: float = 0.0  # vertical iris position relative to eye corners
    iris_valid: float = 0.0   # at least one reliable open eye
    iris_r_y: float = 0.0
    iris_l_y: float = 0.0
    iris_r_valid: float = 0.0
    iris_l_valid: float = 0.0
    lid_r_y: float = 0.0
    lid_l_y: float = 0.0
    lid_r_valid: float = 0.0
    lid_l_valid: float = 0.0
    brow_l: float = 0.0
    brow_r: float = 0.0
    smile: float = 0.0
    opening: float = 0.0  # inner lip gap / mouth width
    width: float = 0.68   # mouth width / outer eye corner distance
    roundness: float = 0.0
    jaw: float = 0.0
    lip_upper: float = 0.0  # upper-up minus roll/press
    lip_lower: float = 0.0  # lower-down minus roll/press
    smile_l: float = 0.0   # anatomical side, before mirroring
    smile_r: float = 0.0
    pucker: float = 0.0  # pursing beyond funnel rounding
