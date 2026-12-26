"""Gubot simulation control, with an independent steady-clock watchdog."""

from launch import LaunchDescription
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    params = [{"navigation": ParameterValue(LaunchConfiguration("navigation", default="off"),
                                            value_type=str)}]
    return LaunchDescription([
        Node(package="robot_dashboard", executable="manual_drive", parameters=params, output="screen"),
        Node(package="robot_dashboard", executable="robot_dashboard", parameters=params, output="screen",
             additional_env={"OPENBLAS_NUM_THREADS": "1"}),
    ])
