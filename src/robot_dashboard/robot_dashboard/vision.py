"""Local, display-only processing of the newest simulated camera frame."""

from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from multiprocessing import get_context
import time

from PyQt5.QtGui import QImage
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image


@lru_cache(maxsize=1)
def _detector(path):
    from cv_bridge import CvBridge
    from face_tracker import process_image
    encodings, names = process_image.load_encodings(path)
    return CvBridge(), process_image.find_and_identify_faces, encodings, names


def _process_frame(msg, path):
    """Keep CPU-heavy native recognition calls out of Qt's heartbeat process."""
    cv, detect, encodings, names = _detector(path)
    frame = cv.imgmsg_to_cv2(msg, "bgr8")
    _, labels, output = detect(frame, encodings, names)
    detail = (" · ".join("Unbekannt" if name == "unknown" else name for name in labels)
              if labels else "Keine Gesichter erkannt")
    return output.tobytes(), detail


class CameraPreview:
    def __init__(self, node, signal):
        self.signal = signal
        self.path = node.declare_parameter(
            "encodings_path", "~/.ros/face_detector/encodings.pkl").value
        self.enabled = False
        self.generation = 0
        self.last = float("-inf")
        self.job = None
        # Spawn a fresh interpreter. Forking a running Qt/ROS process can deadlock.
        self.pool = ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn"))
        node.create_subscription(Image, "camera/image_raw", self.receive,
                                 QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT))

    def enable(self, active):
        if self.enabled != active:
            self.generation += 1
            self.enabled = active
            self.last = time.monotonic() - 0.25

    def receive(self, msg):
        generation = self.generation
        now = time.monotonic()
        if not self.enabled or now - self.last < 0.25 or (self.job and not self.job.done()):
            return
        self.last = now
        self.submit(msg, generation, now)

    def submit(self, msg, generation, started):
        width, height = msg.width, msg.height
        try:
            self.job = self.pool.submit(_process_frame, msg, self.path)
            self.job.add_done_callback(
                lambda job: self.completed(job, generation, started, width, height))
        except RuntimeError as exc:
            self.signal.emit(generation, started, None, f"Kamerafehler · {exc}")

    def completed(self, job, generation, started, width, height):
        if not self.enabled or self.generation != generation:
            return
        try:
            pixels, detail = job.result()
            image = QImage(pixels, width, height, width * 3, QImage.Format_RGB888).rgbSwapped()
            self.signal.emit(generation, started, image, detail)
        except Exception as exc:
            self.signal.emit(generation, started, None, f"Kamerafehler · {type(exc).__name__}: {exc}")

    def close(self):
        self.enable(False)
        self.pool.shutdown(wait=True, cancel_futures=True)
