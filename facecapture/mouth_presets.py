"""Example visual reference poses, not a phoneme classifier.

All values use existing native parameters. Only enabled with camera off.
"""
from .mapping import NEUTRAL

KEYS = ("ParamMouthOpenY", "ParamMouthForm", "ParamMouthWidth", "ParamMouthRound",
        "ParamJawOpen", "ParamLipUpper", "ParamLipLower", "ParamMouthCornerL", "ParamMouthCornerR", "ParamMouthPucker")
# A / I / U / E / O: deliberately different aperture, width, rounding and jaw.
POSES = {
    "A · 大开口": (.96, -.08, .12, .05, .80, .85, .7, 0., 0., 0.),
    "I · 窄开宽口": (.23, .48, .95, 0., .12, .1, -.25, 0., 0., 0.),
    "U · 收窄圆唇": (.38, -.45, -1., 1., .16, .55, .30, 0., 0., .9),
    "E · 扁宽开口": (.51, .30, .76, .03, .34, .28, .08, 0., 0., 0.),
    "O · 圆形开口": (.79, -.28, -.58, 1., .62, .50, .42, 0., 0., 0.),
}

def pose(name, specs=None):
    targets = {**NEUTRAL, **dict(zip(KEYS, POSES[name]))}
    # Stored reference poses use the original -1..1 geometry coordinates.
    # The rebased parameter has the identical shapes at 0, .5, 1.
    key = "ParamMouthWidth"
    spec = (specs or {}).get(key)
    if spec and (spec.low, spec.default, spec.high) == (0., 0., 1.):
        targets[key] = (targets[key] + 1.) / 2
    return targets
