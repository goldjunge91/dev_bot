# Copyright 2026 goldjunge91
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Private, opt-in Humble integration test. Only mock_components may be loaded."""

from contextlib import contextmanager
import os
from pathlib import Path
import runpy
import signal
import subprocess
import xml.etree.ElementTree as ET

import pytest
import yaml

pytestmark = pytest.mark.skipif(
    os.environ.get("GUBOT_MOCK_MANAGERS") != "1", reason="Requires a private ROS domain")
PACKAGE = Path(__file__).resolve().parents[1]
MOCK = "mock_components/GenericSystem"


def mock_description(scope):
    source = PACKAGE.parent / "gubot_description/urdf/gubot_one_main.urdf.xacro"
    xml = subprocess.check_output(
        ["xacro", str(source), "sim_mode:=false", "use_nerf_hardware:=true",
         "hardware_scope:=" + scope], text=True, timeout=15)
    root = ET.fromstring(xml)
    systems = root.findall("ros2_control")
    assert len(systems) == 1
    assert systems[0].get("name") == {"drive": "RealRobot", "nerf": "NerfSystem"}[scope]
    hardware = systems[0].find("hardware")
    hardware.clear()
    ET.SubElement(hardware, "plugin").text = MOCK
    if [p.text for p in root.findall(".//ros2_control/hardware/plugin")] != [MOCK]:
        raise RuntimeError("Only GenericSystem is allowed")
    return ET.tostring(root, encoding="unicode")


@contextmanager
def manager(tmp, scope):
    from ament_index_python.packages import get_package_prefix

    binaries = Path(get_package_prefix("controller_manager")) / "lib/controller_manager"
    params = tmp / (scope + ".yaml")
    params.write_text(yaml.safe_dump({
        "/**": {"ros__parameters": {"robot_description": mock_description(scope)}}}))
    args = [str(binaries / "ros2_control_node"), "--ros-args",
            "--params-file", str(PACKAGE / "config/controllers.yaml"),
            "--params-file", str(params)]
    if scope == "nerf":
        args += ["-r", "__ns:=/nerf_hw"]
        remaps = runpy.run_path(str(PACKAGE / "launch/controller.launch.py"))["OPTIONAL_REMAPS"]
        for src, dst in remaps:
            args += ["-r", f"{src}:={dst}"]
    with subprocess.Popen(args) as proc:
        try:
            controllers = (["mecanum_drive_controller"] if scope == "drive" else
                           ["tilt_controller", "shooter_controller", "arming_controller",
                            "joint_state_broadcaster"])
            name = "/controller_manager" if scope == "drive" else "/nerf_hw/controller_manager"
            subprocess.run([str(binaries / "spawner"), *controllers, "-c", name,
                            "--controller-manager-timeout", "18"], check=True, timeout=38)
            assert proc.poll() is None
            yield proc
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(8)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait(5)


def test_drive_survives_optional_manager_exit(tmp_path):
    import rclpy
    from controller_manager_msgs.srv import ListControllers

    assert os.environ["ROS_LOCALHOST_ONLY"] == "1"
    assert os.environ["ROS_DOMAIN_ID"] == "189"
    rclpy.init()
    probe = rclpy.create_node("manager_isolation_probe")
    client = probe.create_client(ListControllers, "/controller_manager/list_controllers")

    def verify_drive():
        assert client.wait_for_service(timeout_sec=5)
        future = client.call_async(ListControllers.Request())
        rclpy.spin_until_future_complete(probe, future, timeout_sec=5)
        assert future.done()
        assert [(c.name, c.state) for c in future.result().controller] == [
            ("mecanum_drive_controller", "active")]

    try:
        assert not client.wait_for_service(timeout_sec=1)
        with manager(tmp_path, "drive") as drive:
            verify_drive()
            with manager(tmp_path, "nerf"):
                verify_drive()
                for name in ("tilt_controller", "shooter_controller", "arming_controller"):
                    assert probe.count_subscribers("/" + name + "/commands") == 1
            assert drive.poll() is None
            verify_drive()
    finally:
        probe.destroy_node()
        rclpy.shutdown()
