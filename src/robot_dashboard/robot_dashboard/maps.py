"""Map coordinates and the Humble map server/saver clients."""

from datetime import datetime
import math
import time
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from nav2_msgs.srv import LoadMap, SaveMap
from rclpy.clock import Clock, ClockType
from rclpy.time import Time
from std_msgs.msg import String, UInt8
from tf2_ros import TransformException

from .motion import TIMEOUT


def map_files():
    package = Path(get_package_share_directory("gubot_navigation")) / "maps"
    return {p.stem: p for folder in (package, Path.home() / "GubotMaps")
            for p in sorted(folder.glob("*.yaml")) if not p.is_symlink()}


def transform(info, x, y, inverse=False):
    """Grid coordinates use the lower left cell corner and the map origin yaw."""
    origin = info.origin
    angle = 2 * math.atan2(origin.orientation.z, origin.orientation.w)
    c, s = math.cos(angle), math.sin(angle)
    if inverse:
        x, y = x - origin.position.x, y - origin.position.y
        return (c*x + s*y) / info.resolution, (c*y - s*x) / info.resolution
    return (origin.position.x + (c*x - s*y) * info.resolution,
            origin.position.y + (s*x + c*y) * info.resolution)


def free(grid, point):
    if not grid or grid.header.frame_id != "map" or grid.info.resolution <= 0:
        return False
    x, y = transform(grid.info, *point, inverse=True)
    w, h = grid.info.width, grid.info.height
    return (0 <= x < w and 0 <= y < h and len(grid.data) == w*h
            and 0 <= grid.data[int(y)*w + int(x)] < 25)


def robot_pose(node):
    try:
        tf = node.sensors.transforms.lookup_transform("map", "base_link", Time())
    except TransformException:
        return None
    age = node.get_clock().now().nanoseconds - Time.from_msg(tf.header.stamp).nanoseconds
    if not -1_000_000_000 <= age <= 800_000_000:
        return None
    t, q = tf.transform.translation, tf.transform.rotation
    return t.x, t.y, math.atan2(2*(q.w*q.z + q.x*q.y), 1-2*(q.y*q.y + q.z*q.z))


class Maps:
    def __init__(self, node):
        self.node = node
        self.save = node.create_client(SaveMap, "map_saver/save_map")
        self.load = node.create_client(LoadMap, "map_server/load_map")
        self.status = node.create_publisher(String, "gubot_sim/map_status", 1)
        self.ready = node.create_publisher(UInt8, "gubot_sim/map_services", 1)
        self.pending = None
        node.create_subscription(String, "gubot_sim/map_request", self.request, 1)
        node.create_timer(0.5, self.check_timeout, clock=Clock(clock_type=ClockType.STEADY_TIME))

    def check_timeout(self):
        # Discovery of the two services is independent of /map and TF.
        flags = int(self.save.service_is_ready()) + 2 * int(self.load.service_is_ready())
        self.ready.publish(UInt8(data=flags))
        if self.pending is not None and time.monotonic() - self.started > 15:
            future, self.pending = self.pending, None
            future.cancel()
            self.report("Kartendienst antwortet nicht · Kartenstand prüfen")

    def report(self, text):
        self.status.publish(String(data=text))

    def request(self, msg):
        node = self.node
        now = time.monotonic()
        if (self.pending or node.request != "map_idle" or node.check(now)
                or now - node.motion.last_source >= TIMEOUT):
            self.report("Karte nur bei inaktiver Navigation und aktiver Simulation verfügbar")
            return
        try:
            if msg.data == "save":
                folder = Path.home() / "GubotMaps"
                folder.mkdir(exist_ok=True)
                name = datetime.now().strftime("Gubot_%Y%m%d_%H%M%S_%f")
                client = self.save
                req = SaveMap.Request(map_topic="map", map_url=str(folder / name),
                                      image_format="pgm", map_mode="trinary",
                                      free_thresh=0.25, occupied_thresh=0.65)
            elif node.navigation == "map" and msg.data.startswith("load:"):
                name = msg.data[5:]
                client = self.load
                req = LoadMap.Request(map_url=str(map_files()[name]))
            else:
                self.report("Zum Laden mit navigation:=map starten")
                return
            if not client.service_is_ready():
                self.report("Kartendienst noch nicht bereit")
                return
            self.started = now
            self.pending = client.call_async(req)
            self.pending.add_done_callback(lambda future: self.finished(future, name))
        except (KeyError, OSError, RuntimeError) as exc:
            self.report(str(exc))

    def finished(self, future, name):
        if future is not self.pending:
            return
        self.pending = None
        try:
            result = future.result()
            if isinstance(result, LoadMap.Response):
                ok = result.result == LoadMap.Response.RESULT_SUCCESS
                message = "Geladen · " + name
            else:
                ok = result.result
                message = "Gespeichert · ~/GubotMaps/" + name
            self.report(message if ok else "Kartenoperation fehlgeschlagen")
        except Exception as exc:
            self.report(str(exc))
