# gubot_mecanum_drive_controller

`ros2_control` controller for a 4-wheel mecanum-drive mobile base
(`controller_interface::ControllerInterface`, `cmd_vel` → 4× wheel velocity,
publishes odometry).

## Origin

- Originally [`diff_drive_controller`](https://github.com/ros-controls/ros2_controllers)
  (PAL Robotics, 2020).
- Adapted for mecanum kinematics by Husarion:
  <https://github.com/husarion/husarion_controllers>
- Renamed here from `mecanum_drive_controller` to
  `gubot_mecanum_drive_controller` to avoid a name collision: ROS 2 Humble's
  `ros2_controllers` release now ships its own, unrelated, incompatible
  `mecanum_drive_controller` (`ChainableControllerInterface`, different
  authors, different parameter/interface layout). Same name, different code —
  keeping the old name would let colcon's overlay silently shadow the
  official package.

## Maintenance

Maintained as part of this workspace going forward (see `package.xml`).
Original authors (PAL Robotics, Husarion) are preserved under `<author>` for
attribution; only `<maintainer>` changed.

Deliberately excluded from this repo's `pre-commit` formatting
(clang-format / ament_copyright) — see `.pre-commit-config.yaml` — to avoid an
unrelated large reformat as a side effect of the rename. Only the package
identity (name, namespace, plugin alias) was touched; the controller's own
code style is untouched.

The **controller instance name** used at runtime (`mecanum_drive_controller:`
in `controllers.yaml`, spawner arguments, `/mecanum_drive_controller/*`
topics) is unrelated to this package name and was deliberately left
unchanged everywhere it's configured (`gubot_controller`, `mecanum_pico`,
`gubot_description`, `gubot_gazebo`, `gubot_localization`).
