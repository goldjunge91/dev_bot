#!/bin/bash
set -eo pipefail
source /opt/ros/humble/setup.bash
source /ws/install/local_setup.bash
case "$1" in
  smoke)
    ros2 launch gubot_bringup launch_all_real.launch.py --show-args >/dev/null
    xacro "$(ros2 pkg prefix --share gubot_description)/urdf/gubot_one_main.urdf.xacro" \
      sim_mode:=false use_ros2_control:=true show_nerf_model:=true use_nerf_hardware:=false \
      hardware_scope:=drive | python3 /health.py smoke
    ;;
  base)
    exec ros2 launch gubot_bringup launch_all_real.launch.py \
      check_hardware:=true use_nerf_hardware:=false auto_arm:=false \
      launch_camera:=false launch_lidar:=false launch_face_tracker:=false
    ;;
  health) exec python3 /health.py ;;
  *) exit 2 ;;
esac
