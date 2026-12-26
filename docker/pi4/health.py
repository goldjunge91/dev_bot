"""Read-only image and ROS checks. No command topics or reset clients."""
import ctypes
import os
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET

PICO = "/dev/serial/by-id/usb-Raspberry_Pi_Pico_50443405786ACA1C-if00"
WHEELS = {f"{wheel}_wheel_joint" for wheel in ("fl", "fr", "rl", "rr")}
REQUIRED = {"mecanum_drive_controller", "imu_broadcaster", "joint_state_broadcaster"}


def smoke():
    from ament_index_python.packages import get_package_prefix
    from ament_index_python.resources import get_resource
    from controller_manager_msgs.srv import ListControllers
    from diagnostic_msgs.msg import DiagnosticArray
    from sensor_msgs.msg import JointState
    from rclpy.type_support import check_for_type_support

    for msg in (ListControllers, DiagnosticArray, JointState):
        check_for_type_support(msg)
    robot = ET.parse(sys.stdin)
    if robot.findall("ros2_control/hardware/plugin")[0].text != "mecanum_pico/MecanumPicoHardware":
        raise RuntimeError("Unexpected drive plugin")
    if len(robot.findall("ros2_control")) != 1 or robot.findtext(
            "ros2_control/hardware/param[@name='device']") != PICO:
        raise RuntimeError("Expected one Pico system")
    plugins = {
        "mecanum_pico": ("hardware_interface", "MecanumPicoHardware"),
        "gubot_mecanum_drive_controller": ("controller_interface", "MecanumDriveController"),
    }
    for package, (base, name) in plugins.items():
        resource, prefix = get_resource(base + "__pluginlib__plugin", package)
        descriptor = ET.parse(Path(prefix) / resource.strip())
        if descriptor.find(f".//class[@name='{package}/{name}']") is None:
            raise RuntimeError(f"Missing plugin registration for {package}")
        ctypes.CDLL(str(Path(get_package_prefix(package)) / "lib" / f"lib{package}.so"))
    for package in ("robot_localization", "teleop_twist_joy", "twist_mux",
                    "robot_state_publisher", "imu_sensor_broadcaster",
                    "joint_state_broadcaster", "rmw_cyclonedds_cpp"):
        get_package_prefix(package)
    print("Gubot base smoke OK")


def owns_pico():
    # A healthy publisher elsewhere on the host network must not mask a dead local driver.
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if (proc / "comm").read_text().strip() != "ros2_control_node"[:15]:
                continue
            for fd in (proc / "fd").iterdir():
                try:
                    if os.path.samefile(fd, PICO):
                        return True
                except FileNotFoundError:
                    pass
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            pass
    return False


def active(response):
    return REQUIRED <= {c.name for c in response.controller if c.state == "active"}


def connected(message):
    return any(s.name.endswith("Pico Serial Connection") and s.level == b'\x00'
               and any(v.key == "device" and v.value == PICO for v in s.values)
               for s in message.status)


def health():
    import rclpy
    from controller_manager_msgs.srv import ListControllers
    from diagnostic_msgs.msg import DiagnosticArray
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import JointState

    if not owns_pico():
        raise RuntimeError("Local controller has no Pico descriptor")
    rclpy.init()
    node = rclpy.create_node("gubot_pi4_probe")
    seen = set()
    serial_status = []
    imu_failures = None

    def joints(msg):
        if WHEELS <= set(msg.name):
            seen.add("wheels")

    def diagnostics(msg):
        nonlocal imu_failures
        if any("Pico" in status.name for status in msg.status):
            serial_status[:] = [(s.name, s.level, s.message, {v.key: v.value for v in s.values})
                                for s in msg.status]
        if not any(s.name.endswith("Pico Serial Connection") for s in msg.status):
            return
        failures = next((v.value for s in msg.status if s.name.endswith("Pico Serial Connection")
                         for v in s.values if v.key == "imu_read_failures_total"), None)
        rate_ok = any(s.name.endswith("Control Loop Rate") and s.level == b'\x00'
                      for s in msg.status)
        if connected(msg) and rate_ok and failures is not None and failures == imu_failures:
            seen.add("serial")
        else:
            seen.discard("serial")
        imu_failures = failures

    node.create_subscription(JointState, "/joint_states", joints, qos_profile_sensor_data)
    node.create_subscription(DiagnosticArray, "/diagnostics", diagnostics, qos_profile_sensor_data)
    client = node.create_client(ListControllers, "/controller_manager/list_controllers")
    try:
        if not client.wait_for_service(timeout_sec=3):
            raise RuntimeError("No controller manager")
        future = client.call_async(ListControllers.Request())
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.1)
            if future.done() and active(future.result()) and seen == {"wheels", "serial"}:
                if owns_pico():
                    return
        raise RuntimeError(f"Missing controllers or fresh data, received {seen}, Pico {serial_status}")
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    smoke() if sys.argv[1:] == ["smoke"] else health()
