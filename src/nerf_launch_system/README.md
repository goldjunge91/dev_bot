# nerf_launch_system

ROS 2 (Humble) `ros2_control` hardware interface + high-level control
node for the Nerf dart launcher mounted on Gubot One. Talks to a Nerf
Arduino microcontroller (firmware FSM) over serial.

## Package contents

- `hardware/` — `NerfSystem`, a `hardware_interface::SystemInterface`
  plugin (`nerf_launch_system/NerfSystem`). Joints: `trigger_joint`
  (tilt, position), `dart_pusher_joint` (shot trigger, velocity),
  `system_arming_joint` (arm/disarm, position).
- `nerf_launch_system/nerf_control_node.py` — high-level node exposing
  a normalized tilt topic and a fire service on top of the raw
  controller topics.
- `description/` — standalone URDF/xacro + meshes for the launcher
  (also included by `gubot_description` for the full robot).
- `firmware/` — Arduino firmware for the Nerf microcontroller.

[Hardware, firmware and USB checks](DEPLOYMENT.md) cover the full robot.
`gubot_bringup` shows the model by default. The physical USB connection
is opt-in (`use_nerf_hardware:=false` by default), with a separate
`/nerf_hw/controller_manager`. The drive can run without this module.
`hardware.launch.py` and `simulate.launch.py` are standalone tools.

## Build

```bash
colcon build --symlink-install --packages-select nerf_launch_system
source install/setup.bash
```

## Standalone simulation (Gazebo / Ignition Fortress)

```bash
ros2 launch nerf_launch_system simulate.launch.py
```

## Standalone real hardware

```bash
ros2 launch nerf_launch_system hardware.launch.py --show-args
```

## High-level control API

Topic (subscribed): `/nerf/tilt` (`std_msgs/Float64`) — normalized
tilt position:

- `0.0` = down (`tilt_min`, default `-0.52` rad)
- `0.5` = horizontal (`0.0` rad)
- `1.0` = up (`tilt_max`, default `+0.52` rad)

Only simulation (`use_sim_time:=true`) requests the initial tilt
setpoint (default `0.5`). On hardware the node leaves the initial
position unknown and sends no startup tilt request. The software limits
above do not establish the mechanical travel of the mounted unit.

The `/nerf/fire` service (`std_srvs/srv/Trigger`) checks controller
connectivity and recent enable feedback. A successful response means ROS
published a request. Device execution remains unconfirmed. See the
[node implementation](nerf_launch_system/nerf_control_node.py).

## Read-only checks

```bash
ros2 service type /nerf/fire
ros2 topic info /nerf/tilt
```

These endpoints require the high-level node. For the full robot, check
the [bringup options](../gubot_bringup/README.md) first. Close the
launch with Ctrl+C in its own terminal.
