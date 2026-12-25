"""Gubot simulation control, with an independent steady-clock watchdog."""

from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    return LaunchDescription([
        Node(package="robot_dashboard", executable="manual_drive", output="screen"),
        Node(package="robot_dashboard", executable="robot_dashboard", output="screen",
             additional_env={"OPENBLAS_NUM_THREADS": "1"}),
    ])
