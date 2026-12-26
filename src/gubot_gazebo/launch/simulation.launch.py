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

"""
Simulation Launch.

=================
Startet Gazebo, den globalen Clock-Bridge und spawnt den Roboter.
Referenz: rosbot_ws/src/rosbot_ros/rosbot_gazebo/launch/simulation.launch.py

Änderungen:
- SetEnvironmentVariable, SetRemap, SetParameter global gesetzt (Referenz-Pattern)
- gz_log_level 1 statt -v4 (weniger Ausgabe)
- husarion_gz_worlds NICHT verfügbar — lokale World-Datei wird verwendet
- ros_gz_image_bridge entfernt — Bild-Bridging jetzt in gubot_bridge.yaml (spawn_robot)
- gz_bridge.yaml enthält nur /clock (global); Sensor-Topics in gubot_bridge.yaml (per Robot)
"""

from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    ExecuteProcess,
    GroupAction,
    LogInfo,
    RegisterEventHandler,
    SetLaunchConfiguration,
    IncludeLaunchDescription,
    SetEnvironmentVariable,
)
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import (
    LaunchConfiguration,
    PathJoinSubstitution,
    PythonExpression,
)
from launch_ros.actions import Node, SetParameter, SetRemap
from launch_ros.substitutions import FindPackageShare
from nav2_common.launch import RewrittenYaml


def generate_launch_description():
    package_name = "gubot_gazebo"

    world_arg = DeclareLaunchArgument(
        "world",
        # obstacles.world nutzt construction_cone/barrel — die Modelle sind
        # jetzt in gazebo/models/ vendored und werden über den env-hook
        # (IGN_GAZEBO_RESOURCE_PATH, siehe CMakeLists ament_environment_hooks)
        # gefunden.
        default_value=PathJoinSubstitution(
            [FindPackageShare(package_name), "worlds", "obstacles.world"]
        ),
        description="Ignition Gazebo World File (Standard: obstacles.world)",
    )

    use_nerf_hardware_arg = DeclareLaunchArgument(
        "use_nerf_hardware",
        default_value="true",
        description="Enable nerf hardware if true",
    )

    # Kamera-Sensor abschaltbar: unter WSL2 rendert die 640x480-Kamera per
    # Software-GL (llvmpipe) auf der CPU und drueckt den RTF massiv.
    # use_camera:=false entfernt nur den Gazebo-Render-Sensor — Links und
    # TF-Frames der Kamera bleiben erhalten (RViz-Konfig bricht nicht).
    use_camera_arg = DeclareLaunchArgument(
        "use_camera",
        default_value="true",
        description="Include the Gazebo camera sensor "
        "(false: faster sim on WSL2, camera TF frames stay).",
    )

    declare_rviz_arg = DeclareLaunchArgument(
        "rviz",
        default_value="True",
        description="Run RViz simultaneously.",
        choices=["True", "true", "False", "false"],
    )

    # Headless-Modus fuer automatisierte Tests/CI: Gazebo-Server ohne GUI
    # (--headless-rendering -s via husarion gz_sim.launch.py) und ohne RViz.
    # Standard bleibt False — interaktive Sim laeuft immer mit GUI + RViz.
    declare_headless_arg = DeclareLaunchArgument(
        "headless",
        default_value="False",
        description="Run Gazebo server-only without GUI and RViz (for tests/CI).",
        choices=["True", "true", "False", "false"],
    )

    dashboard_arg = DeclareLaunchArgument(
        "dashboard", default_value="false", description="Gubot manual simulation dashboard"
    )

    navigation = LaunchConfiguration("navigation")
    nav_dir = [FindPackageShare("gubot_navigation"), "launch"]
    # Gazebo and the camera share the WSL CPU with DWB. Keep its 20 Hz
    # cycle and limits, sample 819 rather than 3000 trajectories per tick.
    # The BT acknowledgement window is separate from the drive watchdog.
    sim_params = RewrittenYaml(
        source_file=PathJoinSubstitution(
            [FindPackageShare("gubot_navigation"), "config", "nav2_params.yaml"]
        ),
        param_rewrites={
            "default_server_timeout": "200",
            "vx_samples": "9", "vy_samples": "7", "vtheta_samples": "13",
            "debug_trajectory_details": "false",
        },
        convert_types=True,
    )
    # Avoid competing for DDS discovery while Gazebo fetches robot_description.
    # Require actual EKF output, including on slow or paused simulations.
    odometry_ready = ExecuteProcess(
        cmd=["timeout", "90", "ros2", "topic", "echo", "--once", "--no-daemon",
             "--qos-reliability", "best_effort", "/odometry/filtered", "nav_msgs/msg/Odometry"],
        output="log",
        condition=IfCondition(PythonExpression(["'", navigation, "' != 'off'"])),
    )
    nav_group = GroupAction(
        actions=[
            IncludeLaunchDescription(
                PythonLaunchDescriptionSource(PathJoinSubstitution(nav_dir + ["nav2.launch.py"])),
                launch_arguments={
                    "use_sim_time": "true",
                    "params_file": sim_params,
                    "map": LaunchConfiguration("map"),
                    "slam": PythonExpression(["'", navigation, "' == 'slam'"]),
                }.items(),
            ),
            IncludeLaunchDescription(
                PythonLaunchDescriptionSource(
                    PathJoinSubstitution(nav_dir + ["map_saver.launch.py"])
                ),
                launch_arguments={"use_sim_time": "true"}.items(),
            ),
        ],
    )

    def start_navigation(event, context):
        if context.is_shutdown:
            return []
        if event.returncode:
            return [LogInfo(msg="No filtered odometry. Navigation was not started.")]
        return [nav_group]

    # Spawn-Pose durchreichen (z. B. Sonoma Raceway: Terrain liegt nicht
    # bei z=0 — mit z:=1.0 spawnen und fallen lassen).
    pose_args = [
        DeclareLaunchArgument(
            name,
            default_value=default,
            description=f"Spawn-Pose {name} (an spawn_robot durchgereicht).",
        )
        for name, default in (
            ("x", "0.0"),
            ("y", "0.0"),
            ("z", "0.05"),
            ("yaw", "0.0"),
        )
    ]

    world = LaunchConfiguration("world")
    use_nerf_hardware = LaunchConfiguration("use_nerf_hardware")
    use_camera = LaunchConfiguration("use_camera")
    rviz = LaunchConfiguration("rviz")
    headless = LaunchConfiguration("headless")

    dashboard = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [FindPackageShare("robot_dashboard"), "launch", "dashboard.launch.py"]
            )
        ),
        condition=IfCondition(
            PythonExpression([
                "'", LaunchConfiguration("dashboard"), "'.lower() == 'true' and '",
                headless, "'.lower() != 'true'",
            ])
        ),
    )

    # Gazebo (Ignition Fortress / gz_sim)
    gz_sim = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [FindPackageShare("husarion_gz_worlds"), "launch", "gz_sim.launch.py"]
            )
        ),
        launch_arguments={
            "gz_world": world,
            "gz_gui": LaunchConfiguration(
                "gz_gui",
                default=PathJoinSubstitution(
                    [FindPackageShare(package_name), "config", "gubot.config"]
                ),
            ),
            "gz_log_level": "1",
            # husarion gz_sim.launch.py macht eval() auf den Wert — auf die
            # Python-Literale "True"/"False" normalisieren (akzeptiert auch
            # headless:=true).
            "gz_headless_mode": PythonExpression(
                ["'True' if '", headless, "'.lower() == 'true' else 'False'"]
            ),
        }.items(),
    )

    # Globaler Clock-Bridge (nur /clock — Sensor-Topics in gubot_bridge.yaml per Robot)
    gz_bridge_config = PathJoinSubstitution(
        [FindPackageShare(package_name), "config", "gz_bridge.yaml"]
    )
    gz_bridge = Node(
        package="ros_gz_bridge",
        executable="parameter_bridge",
        name="gz_bridge",
        parameters=[{"config_file": gz_bridge_config}],
    )

    # Spawn Robot (inkl. controller, EKF, per-robot bridge)
    spawn_robot = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [FindPackageShare(package_name), "launch", "spawn_robot.launch.py"]
            )
        ),
        launch_arguments={
            "use_nerf_hardware": use_nerf_hardware,
            "use_camera": use_camera,
            "x": LaunchConfiguration("x"),
            "y": LaunchConfiguration("y"),
            "z": LaunchConfiguration("z"),
            "yaw": LaunchConfiguration("yaw"),
        }.items(),
    )

    # RViz (Referenz: description/launch/rviz.launch.py — hier direkter Node)
    rviz_config = PathJoinSubstitution(
        [FindPackageShare("gubot_description"), "rviz", "main.rviz"]
    )
    # headless unterdrueckt RViz unabhaengig vom rviz-Arg (kein GUI in CI).
    rviz_node = Node(
        package="rviz2",
        executable="rviz2",
        arguments=["-d", rviz_config],
        condition=IfCondition(
            PythonExpression(
                [
                    "'",
                    rviz,
                    "'.lower() == 'true' and '",
                    headless,
                    "'.lower() != 'true'",
                ]
            )
        ),
    )

    return LaunchDescription(
        [
            world_arg,
            use_nerf_hardware_arg,
            use_camera_arg,
            declare_rviz_arg,
            declare_headless_arg,
            dashboard_arg,
            DeclareLaunchArgument("navigation", default_value="off",
                                  choices=["off", "slam", "map"],
                                  description="Start Nav2 with SLAM, AMCL (map), or neither."),
            DeclareLaunchArgument(
                "map", description="AMCL map YAML for navigation:=map.",
                default_value=PathJoinSubstitution(
                    [FindPackageShare("gubot_navigation"), "maps", "obstacles.yaml"]
                ),
            ),
            *pose_args,
            # NEU: Globale SetEnvironmentVariable, SetRemap, SetParameter (Referenz-Pattern)
            SetEnvironmentVariable(name="RCUTILS_COLORIZED_OUTPUT", value="1"),
            # NEU: Software-Rendering erzwingen (verhindert GL3PlusTextureGpu/OGRE-Absturz WSL2)
            SetEnvironmentVariable(name="LIBGL_ALWAYS_SOFTWARE", value="1"),
            SetRemap("/diagnostics", "diagnostics"),
            SetRemap("/tf", "tf"),
            SetRemap("/tf_static", "tf_static"),
            # Only the dashboard simulation listens to this separate mux input.
            SetLaunchConfiguration(
                "mux_config",
                PathJoinSubstitution([FindPackageShare("gubot_controller"), "config",
                                      "dashboard_mux.yaml"]),
                condition=IfCondition(LaunchConfiguration("dashboard")),
            ),
            SetParameter(name="use_sim_time", value=True),
            gz_sim,
            gz_bridge,
            spawn_robot,
            RegisterEventHandler(OnProcessExit(
                target_action=odometry_ready, on_exit=start_navigation,
            )),
            odometry_ready,
            rviz_node,
            dashboard,
        ]
    )
