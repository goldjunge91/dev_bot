#!/bin/bash
set -eo pipefail
source /opt/ros/humble/setup.bash
source /ws/install/local_setup.bash
launch=(ros2 launch gubot_gazebo simulation.launch.py)

case "$1" in
  smoke)
    for pkg in robot_dashboard gubot_navigation slam_toolbox nav2_bringup rviz2; do
      ros2 pkg prefix "$pkg"
    done
    python3 -c 'import cv2, face_recognition, robot_dashboard.dashboard_node'
    ign gazebo --versions
    command -v launch_test
    "${launch[@]}" --show-args >/dev/null
    ;;
  headless)
    exec "${launch[@]}" headless:=true rviz:=false use_camera:=false dashboard:=false
    ;;
  gui)
    exec "${launch[@]}" headless:=false rviz:=true use_camera:=true dashboard:=true navigation:=slam
    ;;
  health)
    exec python3 /tests/probe.py
    ;;
  test)
    export GUBOT_E2E=1
    exec timeout -k 30s -s INT 300s launch_test /tests/test_e2e_sim_drive.py
    ;;
  gui-test)
    exec xvfb-run -a -s '-screen 0 1600x900x24' python3 /tests/probe.py --gui
    ;;
  *)
    echo 'Expected headless, gui, health, smoke, test or gui-test' >&2
    exit 2
    ;;
esac
