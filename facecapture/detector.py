"""Single-face MediaPipe Tasks adapter. Only normalized features leave detection."""
from math import atan2, degrees, dist, hypot, isfinite
from pathlib import Path

from .sample import Sample


class DetectorError(RuntimeError):
    """A diagnostic suitable for the control panel, without paths or frame data."""


def _angles(matrix):
    # Canonical face to metric camera coordinates (+X right, +Y up, +Z toward
    # camera). Decompose Rz(roll) Ry(yaw) Rx(-pitch); uniform scale cancels.
    x, y, z = matrix[:3]
    return (degrees(atan2(-z[0], hypot(x[0], y[0]))),
            degrees(atan2(-z[1], z[2])),
            degrees(atan2(y[0], x[0])))


def iris_vertical(points, width, height, blink_l, blink_r):
    """Relative vertical iris position, normalized by each eye's corner distance.

    MediaPipe's centers: 468 (right iris), 473 (left iris).
    Project onto the local up direction to remove in-plane head roll.
    Never use an eye with closed lids or unavailable coordinates.
    """
    values = []
    for left, right, iris, blink in ((33, 133, 468, blink_r), (362, 263, 473, blink_l)):
        if blink >= .80 or len(points) <= iris:
            continue
        a, b, c = points[left], points[right], points[iris]
        if any(v is None for v in (a,b,c)):
            continue
        ax, ay = a.x*width, a.y*height
        bx, by = b.x*width, b.y*height
        cx, cy = c.x*width, c.y*height
        dx,dy=bx-ax,by-ay
        length2=dx*dx+dy*dy
        if not all(isfinite(v) for v in (ax,ay,bx,by,cx,cy)) or length2 < 16:
            continue
        v = ((cx-(ax+bx)/2)*dy-(cy-(ay+by)/2)*dx)/length2
        if abs(v) <= .6:
            values.append((4*v, 1.-blink))
    total=sum(weight for _,weight in values)
    return (sum(v*w for v,w in values)/total,1.) if total else (0.,0.)


def iris_candidates(points, width, height, blink_l, blink_r):
    """Independent eyes and aperture-relative signals for optional calibration.

    The same eye-local corner axis removes camera roll. The lid ratio measures
    where the iris lies within the visible vertical opening; never divide by a
    nearly closed eye or accept an iris well beyond its aperture.
    """
    out = {}
    for side, i, j, iris, upper, lower, blink in (
        ("r",33,133,468,159,145,blink_r),
        ("l",362,263,473,386,374,blink_l),
    ):
        if blink >= .80 or len(points) <= iris:
            continue
        a,b,c = points[i],points[j],points[iris]
        if any(p is None for p in (a,b,c)):
            continue
        ax,ay,bx,by = a.x*width,a.y*height,b.x*width,b.y*height
        dx,dy=bx-ax,by-ay
        norm=dx*dx+dy*dy
        if not isfinite(norm) or norm<16:
            continue
        def project(p):
            return ((p.x*width-(ax+bx)/2)*dy-(p.y*height-(ay+by)/2)*dx)/norm
        v=project(c)
        if not isfinite(v) or abs(v)>.6:
            continue
        out.update({f"iris_{side}_y":4*v,f"iris_{side}_valid":1.})
        if points[upper] is None or points[lower] is None:
            continue
        top,bottom=project(points[upper]),project(points[lower])
        gap=top-bottom
        if not isfinite(gap) or gap<.065:
            continue
        fraction=(v-bottom)/gap
        if isfinite(fraction) and -.2<=fraction<=1.2:
            out.update({f"lid_{side}_y":2*(fraction-.5),f"lid_{side}_valid":1.})
    return out


def features(result, width: int, height: int) -> Sample | None:
    """Extract from unflipped input. L/R always refer to the subject."""
    if not result.face_landmarks:
        return None
    if not result.face_blendshapes or not result.facial_transformation_matrixes:
        raise DetectorError("检测模型缺少表情或头姿输出，请使用完整的 Face Landmarker 权重。")

    points = result.face_landmarks[0]
    matrix = result.facial_transformation_matrixes[0]
    if not all(isfinite(v) for row in matrix[:3] for v in row[:3]):
        return None
    if hypot(matrix[0][0], matrix[1][0]) < 1e-6:
        return None
    yaw, pitch, roll = _angles(matrix)

    # Landmark Z uses approximately the same scale as X. Include depth so a
    # modest yaw does not mechanically contract the mouth in screen space.
    def position(i):
        p = points[i]
        return p.x * width, p.y * height, p.z * width

    eye_span = dist(position(33), position(263))
    lip_span = dist(position(61), position(291))
    gap = dist(position(13), position(14))
    if not all(isfinite(v) for v in (eye_span, lip_span, gap)) or min(eye_span, lip_span) < 1:
        return None

    blend = {c.category_name: c.score for c in result.face_blendshapes[0]}
    if not all(isfinite(v) for v in blend.values()):
        return None

    def mean(name):
        return (blend[name + 'Left'] + blend[name + 'Right']) / 2

    def optional_mean(name):
        return (blend.get(name + 'Left', 0.) + blend.get(name + 'Right', 0.)) / 2

    def brow(side):
        return (blend['browInnerUp'] + blend['browOuterUp' + side]) / 2 - blend['browDown' + side]

    # Looking screen-right is abduction of the subject's left eye and
    # adduction of their right eye. Mirroring belongs to the mapping stage.
    try:
        iris_y, iris_valid = iris_vertical(points, width, height, blend['eyeBlinkLeft'], blend['eyeBlinkRight'])
        return Sample(
            yaw=yaw, pitch=pitch, roll=roll,
            iris_gaze_y=iris_y, iris_valid=iris_valid,
            **iris_candidates(points,width,height,blend['eyeBlinkLeft'],blend['eyeBlinkRight']),
            blink_l=blend['eyeBlinkLeft'], blink_r=blend['eyeBlinkRight'],
            gaze_x=(blend['eyeLookOutLeft'] + blend['eyeLookInRight']
                    - blend['eyeLookInLeft'] - blend['eyeLookOutRight']) / 2,
            gaze_y=mean('eyeLookUp') - mean('eyeLookDown'),
            brow_l=brow('Left'), brow_r=brow('Right'),
            opening=gap / lip_span, width=lip_span / eye_span,
            smile=mean('mouthSmile') - mean('mouthFrown'),
            roundness=max(blend['mouthPucker'], blend['mouthFunnel']),
            jaw=blend['jawOpen'],
            pucker=max(0., blend['mouthPucker'] - .65 * blend['mouthFunnel']),
            lip_upper=optional_mean('mouthUpperUp') - max(blend.get('mouthRollUpper', 0.), .35 * optional_mean('mouthPress')),
            lip_lower=optional_mean('mouthLowerDown') - max(blend.get('mouthRollLower', 0.), .35 * optional_mean('mouthPress')),
            smile_l=blend['mouthSmileLeft'],
            smile_r=blend['mouthSmileRight'],
        )
    except KeyError:
        raise DetectorError("检测模型的表情类别不完整，请检查 Face Landmarker 权重。") from None


class Detector:
    def __init__(self, task_path: str):
        try:
            import cv2
            import mediapipe as mp
        except Exception:
            raise DetectorError("无法导入 OpenCV 或 MediaPipe，请检查当前 Python 环境。") from None

        try:
            model = Path(task_path).read_bytes()
            if not model:
                raise ValueError
        except (ValueError, OSError):
            raise DetectorError("本地 face_landmarker.task 缺失、为空或无法读取。") from None

        self.cv2 = cv2
        self.mp = mp
        try:
            vision = mp.tasks.vision
            base = mp.tasks.BaseOptions
            options = vision.FaceLandmarkerOptions(
                base_options=base(model_asset_buffer=model, delegate=base.Delegate.CPU),
                running_mode=vision.RunningMode.VIDEO,
                num_faces=1,
                output_face_blendshapes=True,
                output_facial_transformation_matrixes=True,
            )
            self.landmarker = vision.FaceLandmarker.create_from_options(options)
        except Exception:
            raise DetectorError("Face Landmarker 初始化失败，请检查 MediaPipe 版本及权重文件。") from None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.landmarker.close()

    def detect(self, bgr, timestamp_ms: int) -> Sample | None:
        """Caller supplies strictly increasing monotonic timestamps in milliseconds."""
        try:
            rgb = self.cv2.cvtColor(bgr, self.cv2.COLOR_BGR2RGB)
            image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
            result = self.landmarker.detect_for_video(image, timestamp_ms)
            return features(result, rgb.shape[1], rgb.shape[0])
        except DetectorError:
            raise
        except Exception:
            raise DetectorError("面部检测失败，请检查帧格式、时间戳及检测模型。") from None
