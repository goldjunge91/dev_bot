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

"""Tests for verifying launch file syntax and start script behavior."""

import os
import runpy
from pathlib import Path
import shutil
import subprocess
import tempfile
from unittest.mock import patch

from ament_index_python.packages import get_package_share_directory

# Workspace-Root dynamisch aus der Testdatei ableiten
_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_SOURCES_DIR = Path(_TEST_DIR).parents[1]


def test_optional_port_uses_override_and_skips_unavailable_module():
    from launch import LaunchContext

    preflight = runpy.run_path(str(Path(_TEST_DIR).parent / "launch/preflight.py"))
    for exists, accessible, expected in (
            (False, False, "false"), (True, False, "false"), (True, True, "true")):
        context = LaunchContext()
        context.launch_configurations.update(use_nerf_hardware="true", nerf_port="/mock/optional")
        action = preflight["optional_nerf_action"]()
        with patch("os.path.exists", return_value=exists) as check, \
                patch("os.access", return_value=accessible):
            actions = action.execute(context)
        check.assert_called_once_with("/mock/optional")
        for item in actions:
            item.execute(context)
        assert context.launch_configurations["use_nerf_hardware"] == expected


def test_launch_all_real_syntax_and_dependencies():
    """
    Test launch file syntax and dependencies.

    Testet, ob das Launch-File syntaktisch korrekt ist und alle referenzierten
    Pakete (wie face_tracker) vorhanden sind.
    """
    package_dir = get_package_share_directory("gubot_bringup")
    launch_file_path = os.path.join(package_dir, "launch", "launch_all_real.launch.py")

    result = subprocess.run(
        ["ros2", "launch", launch_file_path, "--show-args"],
        capture_output=True,
        text=True,
    )
    assert (
        result.returncode == 0
    ), f"Fehler im Launch-File (fehlende Pakete oder Syntaxfehler):\n{result.stderr}"


def test_start_robot_sh_execution_dry_run():
    """
    Test the start_robot.sh execution using a mock ros2 command.

    Testet das start_robot.sh Skript, indem der ros2 launch Befehl durch ein
    Mock ersetzt wird. So wird sichergestellt, dass keine
    Variablen-Initialisierungsfehler (--face) mehr auftreten.
    """
    # Recreate the workspace layout with an inert setup and launch command.
    # This works even when the real install directory lives in the WSL cache.
    with tempfile.TemporaryDirectory(dir=_TEST_DIR) as tmp:
        root = Path(tmp)
        relative = Path("src/gubot_utils/scripts/start_robot.sh")
        script = root / relative
        script.parent.mkdir(parents=True)
        shutil.copyfile(_SOURCES_DIR / "gubot_utils/scripts/start_robot.sh", script)
        (root / "install").mkdir()
        (root / "install/setup.bash").write_text('ros2() { echo "Mocked ros2 $*"; }\n')
        for args, expected in (([], "false"), (["--face"], "true")):
            result = subprocess.run(
                ["bash", str(script), *args, "--target", "schatz"],
                cwd=root, capture_output=True, text=True, timeout=10,
            )
            assert result.returncode == 0, result.stdout + result.stderr
            assert "Mocked ros2 launch gubot_bringup" in result.stdout
            assert f"launch_face_tracker:={expected}" in result.stdout.split()
            assert "auto_arm:=false" in result.stdout.split()

        result = subprocess.run(
            ["bash", str(script), "--target"],
            cwd=root, capture_output=True, text=True, timeout=10,
        )
        assert result.returncode == 2
        assert "Mocked ros2" not in result.stdout
