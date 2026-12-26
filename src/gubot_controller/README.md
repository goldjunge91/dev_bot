# gubot_controller

ros2_control-Bringup für `gubot_one`: startet `robot_state_publisher`
(über `gubot_description`), `twist_mux`, den `controller_manager` (nur bei
echter Hardware — in der Simulation übernimmt `gz_ros2_control` das) und
die Spawner für Mecanum-Antrieb, IMU, Joint States und optional den Blaster.

Wird eingebunden von `gubot_gazebo/launch/spawn_robot.launch.py` (Sim) bzw.
`gubot_bringup/launch/launch_all_real.launch.py` (echte Hardware) — siehe
[`gubot_gazebo/README.md`](../gubot_gazebo/README.md) und
[`gubot_bringup/README.md`](../gubot_bringup/README.md). Kann aber auch
eigenständig getestet werden (z. B. für Controller-Debugging ohne Gazebo).

## Inhalt

```
launch/controller.launch.py     # RSP + twist_mux + controller_manager + Spawner
config/controllers.yaml         # controller_manager: Controller-Typen + Parameter
config/twist_mux.yaml           # Prioritäten für cmd_vel-Quellen
```

## Schnellstart

```bash
source /opt/ros/humble/setup.bash
colcon build --symlink-install --packages-up-to gubot_controller
source install/setup.bash

# Startargumente prüfen, ohne Geräte zu öffnen
ros2 launch gubot_controller controller.launch.py --show-args
```

> Für eine reine Simulation nicht dieses Launch-File direkt starten,
> sondern `ros2 launch gubot_gazebo simulation.launch.py` — das bindet
> `controller.launch.py` bereits mit `use_sim_time:=true` ein.

## Launch-Argumente (`controller.launch.py`)

| Argument | Standard | Bedeutung |
|---|---|---|
| `use_sim_time` | `false` | `true`: kein eigener `ros2_control_node` (der läuft in Gazebo via `gz_ros2_control`), ROS-Zeit von `/clock`. `false`: startet `ros2_control_node` selbst (echte Hardware). |
| `use_ros2_control` | `true` | Bindet den `<ros2_control>`-Block ins URDF ein. |
| `use_nerf_hardware` | `false` | Aktiviert die optionale Controller-Kette. Auf Hardware verwendet sie den eigenen Manager `/nerf_hw/controller_manager`. |
| `show_nerf_model` | `false` | Zeigt das Modell auch ohne serielle Verbindung. Der vollständige Basisstart setzt diesen Wert auf `true`. |
| `nerf_port` | Leonardo by-id-Pfad | USB-Gerät des optionalen Managers. |
| `use_camera` | `true` | An `load_urdf.launch.py` durchgereicht. |
| `auto_arm` | `false` | Startparameter des `nerf_control_node` — Nerf-System beim Start automatisch scharfschalten. **Vorsicht auf echter Hardware.** |

Für den realen Roboter den [Basisstart mit Geräteprüfung](../../HARDWARE.md#raspberry-pi)
verwenden. Vor dem Start bleibt die automatische Freigabe deaktiviert.

## Twist Mux (`twist_mux.yaml`)

Priorisiert `cmd_vel`-Quellen (höher gewinnt), Output geht per Remap auf
`/cmd_vel`:

| Quelltopic | Priorität | Timeout |
|---|---|---|
| `cmd_vel_joy` (Joystick) | 100 | 0.5 s |
| `cmd_vel_tracker` (Gesichtsverfolgung) | 20 | 0.5 s |
| `cmd_vel_nav` (Navigation) | 10 | 0.5 s |

```bash
# Ohne Fahrbefehl prüfen
ros2 topic info /cmd_vel
```

## Geladene Controller (`controllers.yaml`)

| Controller | Typ | Zweck |
|---|---|---|
| `mecanum_drive_controller` | `gubot_mecanum_drive_controller/MecanumDriveController` | `cmd_vel` → 4× Radgeschwindigkeit, publiziert Odometrie. |
| `imu_broadcaster` | `imu_sensor_broadcaster/IMUSensorBroadcaster` | Publiziert `imu/data`. |
| `joint_state_broadcaster` | `joint_state_broadcaster/JointStateBroadcaster` | Publiziert `/joint_states`. |
| `tilt_controller` | `position_controllers/JointGroupPositionController` | Nerf-Launcher Neigung. |
| `shooter_controller` | `velocity_controllers/JointGroupVelocityController` | Dart-Schieber (`dart_pusher_joint`). |
| `arming_controller` | `forward_command_controller/ForwardCommandController` | Nerf-Sicherung (scharf/entschärft). |

`controller_manager.update_rate: 100` Hz (`ros__parameters` unter `/**:`,
damit es mit und ohne Namespace funktioniert).

**Wichtiger Kinematik-Parameter:** `mecanum_drive_controller.wheel_radius`
(aktuell `0.05` m) und `wheel_separation_x/y` (`0.226`/`0.297` m) müssen zu
den Maßen in
[`gubot_description/config/robot_dimensions.yaml`](../gubot_description/config/robot_dimensions.yaml)
passen (`wheel_radius`, `2 × wheel_offset_x/y`) — sonst driftet die
Odometrie. Wird durch `gubot_controller/tests/test_controller_yaml.py` und
`gubot_description/tests/test_urdf_variants.py` (Drift-Wache) abgesichert.

## Nützliche Introspektions-Befehle

```bash
ros2 control list_controllers
ros2 control list_hardware_interfaces
ros2 topic echo /odometry/wheels
ros2 topic pub -1 /cmd_vel geometry_msgs/msg/Twist "{linear: {x: 0.2}}"
```

## Tests

```bash
colcon test --packages-select gubot_controller
colcon test-result --verbose
# oder direkt:
python3 -m pytest src/gubot_controller/tests/ -q
```
