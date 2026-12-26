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
Controller Launch.

=================
Startet robot_state_publisher, twist_mux, den controller_manager (nur echte
Hardware) und alle ros2_control Spawner.
"""

from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    EmitEvent,
    LogInfo,
    IncludeLaunchDescription,
    RegisterEventHandler,
    SetLaunchConfiguration,
    TimerAction,
)
from launch.conditions import IfCondition, UnlessCondition
from launch.event_handlers import OnProcessExit, OnProcessIO
from launch.events import Shutdown
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import Command, LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare


OPTIONAL_REMAPS = [
    ("tilt_controller/commands", "/tilt_controller/commands"),
    ("shooter_controller/commands", "/shooter_controller/commands"),
    ("arming_controller/commands", "/arming_controller/commands"),
    ("joint_states", "/joint_states"),
]


def generate_launch_description():
    package_name = "gubot_controller"

    use_sim_time = LaunchConfiguration("use_sim_time", default="false")
    use_ros2_control = LaunchConfiguration("use_ros2_control", default="true")
    use_nerf_hardware = LaunchConfiguration(
        "use_nerf_hardware", default="false")
    use_camera = LaunchConfiguration("use_camera", default="true")
    auto_arm = LaunchConfiguration("auto_arm", default="false")

    # 1. Load URDF (Robot State Publisher)
    # controller_config wird mit Standardpfad geladen (überschreibbar)
    load_urdf = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [FindPackageShare("gubot_description"),
                 "launch", "load_urdf.launch.py"]
            )
        ),
        launch_arguments={
            "use_sim_time": use_sim_time,
            "use_ros2_control": use_ros2_control,
            "use_nerf_hardware": use_nerf_hardware,
            "show_nerf_model": LaunchConfiguration("show_nerf_model"),
            "use_camera": use_camera,
        }.items(),
    )

    # 2. Twist Mux
    twist_mux_config = PathJoinSubstitution(
        [FindPackageShare(package_name), "config", "twist_mux.yaml"]
    )
    twist_mux = Node(
        package="twist_mux",
        executable="twist_mux",
        parameters=[LaunchConfiguration("mux_config", default=twist_mux_config)],
        # /cmd_vel ist der gemeinsame Topic-Vertrag (Sim + Real): der Controller
        # wird per Remap auf cmd_vel gelegt — in der Sim durch das gz-Plugin
        # (ros2_control_gazebo_ign_fortress.xacro), auf echter Hardware durch
        # die Remappings am ros2_control_node unten.
        remappings=[("/cmd_vel_out", "/cmd_vel")],
    )

    # 3. Controller Manager (ros2_control_node) — NUR echte Hardware.
    # In der Simulation startet gz_ros2_control den Manager im Gazebo-Prozess.
    # robot_description kommt per Topic vom robot_state_publisher (load_urdf);
    # die Remappings spiegeln exakt die <ros>-Remappings des Sim-Plugins,
    # damit Sim und Real denselben Topic-Vertrag haben (Referenz-Pattern
    # rosbot_controller/launch/controller.launch.py).
    controller_config = PathJoinSubstitution(
        [FindPackageShare(package_name), "config", "controllers.yaml"]
    )
    controller_manager = Node(
        package="controller_manager",
        executable="ros2_control_node",
        parameters=[controller_config],
        remappings=[
            ("mecanum_drive_controller/cmd_vel_unstamped", "cmd_vel"),
            ("mecanum_drive_controller/odom", "odometry/wheels"),
            (
                "mecanum_drive_controller/transition_event",
                "_mecanum_drive_controller/transition_event",
            ),
            ("imu_broadcaster/imu", "imu/data"),
            ("imu_broadcaster/transition_event",
             "_imu_broadcaster/transition_event"),
            (
                "joint_state_broadcaster/transition_event",
                "_joint_state_broadcaster/transition_event",
            ),
            ("~/robot_description", "robot_description"),
        ],
        output="screen",
        condition=UnlessCondition(use_sim_time),
    )

    # 4. Controller Spawner — Referenz-Pattern: einzelner Aufruf mit allen Controllern
    controllers_spawner = Node(
        package="controller_manager",
        executable="spawner",
        arguments=[
            "mecanum_drive_controller",
            "imu_broadcaster",
            "joint_state_broadcaster",
            "-c",
            "controller_manager",
            "--controller-manager-timeout",
            "60",
            # Gazebo may pause physics during initial software rendering.
            "--switch-timeout",
            LaunchConfiguration("drive_switch_timeout", default="5"),
            "--service-call-timeout",
            LaunchConfiguration("drive_service_timeout", default="10"),
        ],
    )

    # TimerAction: controller_manager muss bereit sein (wie Referenz: 2.0s)
    delayed_controllers_spawner = TimerAction(
        period=2.0, actions=[controllers_spawner])

    # Stderr-Monitor: Shutdown bei fatalen Fehlern (Referenz-Pattern)
    def check_if_log_is_fatal(event):
        red_color = "\033[91m"
        reset_color = "\033[0m"
        msg = event.text.decode().lower()
        if ("fatal" in msg or "failed" in msg) and "attempt" not in msg:
            print(
                f"{red_color}Fatal error: {event.text}. Emitting shutdown...{reset_color}")
            return EmitEvent(event=Shutdown(reason="Spawner failed"))

    controllers_monitor = RegisterEventHandler(
        OnProcessIO(
            target_action=controllers_spawner,
            on_stderr=check_if_log_is_fatal,
        )
    )

    # 5. Nerf-Kette (nur wenn use_nerf_hardware=true)
    # Spawner startet sequenziell NACH dem Basis-Spawner (OnProcessExit) —
    # verhindert DDS "Thundering Herd" (Pattern aus launch_robot.launch.py).
    # Never load the optional serial plugin in the drive process. The second
    # manager uses the same geometry but only owns the three optional joints.
    optional_description = Command([
        "xacro ", PathJoinSubstitution([
            FindPackageShare("gubot_description"), "urdf", "gubot_one_main.urdf.xacro"]),
        " sim_mode:=false use_nerf_hardware:=true hardware_scope:=nerf nerf_port:=",
        LaunchConfiguration("nerf_port"),
    ])
    optional_manager = Node(
        package="controller_manager", executable="ros2_control_node",
        namespace="nerf_hw", output="screen",
        parameters=[controller_config, {
            "robot_description": ParameterValue(optional_description, value_type=str),
        }],
        remappings=OPTIONAL_REMAPS,
    )

    def optional_spawner(manager, extra=()):
        return Node(
            package="controller_manager", executable="spawner",
            arguments=["tilt_controller", "shooter_controller", "arming_controller",
                       *extra, "-c", manager, "--controller-manager-timeout", "60"],
            output="screen",
        )

    nerf_controllers_spawner = optional_spawner("controller_manager")
    hardware_spawner = optional_spawner(
        "/nerf_hw/controller_manager", ("joint_state_broadcaster",))

    def after_drive(event, context):
        if event.returncode != 0:
            return [EmitEvent(event=Shutdown(reason="Drive controllers unavailable"))]
        if not IfCondition(use_nerf_hardware).evaluate(context):
            return []
        if IfCondition(use_sim_time).evaluate(context):
            return [nerf_controllers_spawner]
        return [optional_manager, hardware_spawner]

    delayed_nerf_spawner = RegisterEventHandler(
        OnProcessExit(
            target_action=controllers_spawner,
            on_exit=after_drive,
        )
    )

    # Only the Gazebo URDF exposes these two visual joints.
    sim_flywheels = Node(
        package="controller_manager",
        executable="spawner",
        arguments=["sim_flywheels", "-c", "controller_manager"],
        output="screen",
        condition=IfCondition(use_sim_time),
    )

    # High-Level Nerf Control Node — startet nach den Nerf-Spawnern
    nerf_control = Node(
        package="nerf_launch_system",
        executable="nerf_control_node",
        output="screen",
        parameters=[{"auto_arm": auto_arm}],
        remappings=[
            ("/trigger_controller/commands", "/tilt_controller/commands"),
            ("/pusher_controller/commands", "/shooter_controller/commands"),
        ],
        condition=IfCondition(use_nerf_hardware),
    )

    def start_optional_controls(event, context):
        if event.returncode != 0:
            return [LogInfo(msg="Nerf controllers unavailable. Drive remains active.")]
        return [nerf_control, sim_flywheels]

    delayed_nerf_control = RegisterEventHandler(
        OnProcessExit(
            target_action=nerf_controllers_spawner,
            on_exit=start_optional_controls,
        )
    )
    hardware_control = RegisterEventHandler(
        OnProcessExit(target_action=hardware_spawner, on_exit=start_optional_controls)
    )

    return LaunchDescription(
        [
            DeclareLaunchArgument("use_sim_time", default_value="false",
                                  description="Use the simulator clock and Gazebo controllers."),
            DeclareLaunchArgument("use_ros2_control", default_value="true",
                                  description="Include ros2_control in the robot description."),
            DeclareLaunchArgument("use_nerf_hardware", default_value="false",
                                  description="Enable the optional module, simulated in Gazebo."),
            DeclareLaunchArgument("show_nerf_model", default_value="false",
                                  description="Show the model without opening a serial port."),
            DeclareLaunchArgument(
                "nerf_port",
                default_value="/dev/serial/by-id/usb-Arduino_LLC_Arduino_Leonardo-if00",
                description="USB device for the optional controller manager.",
            ),
            DeclareLaunchArgument(
                "use_camera",
                default_value="true",
                description="Include the Gazebo camera sensor in the URDF.",
            ),
            DeclareLaunchArgument(
                "auto_arm",
                default_value="false",
                description="Auto-arm the Nerf launcher on startup",
            ),
            load_urdf,
            twist_mux,
            controller_manager,
            SetLaunchConfiguration(
                "drive_switch_timeout", "45", condition=IfCondition(use_sim_time)),
            SetLaunchConfiguration(
                "drive_service_timeout", "50", condition=IfCondition(use_sim_time)),
            delayed_controllers_spawner,
            controllers_monitor,
            delayed_nerf_spawner,
            delayed_nerf_control,
            hardware_control,
        ]
    )
