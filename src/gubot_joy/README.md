# gubot_joy

Joystick-Teleop für `gubot_one`: `joy_node` + `teleop_twist_joy` + eine eigene
Node zur Steuerung des Nerf-Launchers über denselben Controller (Schema:
Husarions [`rosbot_joy`](https://github.com/husarion/rosbot_ros/tree/jazzy/rosbot_joy)).

## Inhalt

```
launch/joystick.launch.py   # joy_node + teleop_node + nerf_joy
config/joystick.yaml        # joy_node + teleop_node Parameter
scripts/teleop__nerf_joystick.py   # Joystick -> Nerf-Tilt/Fire
```

## Nodes

1. `joy_node` (Paket `joy`) — liest Rohdaten vom Controller (`/dev/input/js0`) → `/joy`.
2. `teleop_node` (Paket `teleop_twist_joy`) — `/joy` → `/cmd_vel_joy`.
3. `nerf_joy` (`teleop__nerf_joystick.py`, dieses Paket) — `/joy` → Nerf-Launcher
   Tilt/Fire-Kommandos.

## Verwendung

```bash
# Auf dem Remote-PC mit angeschlossenem Gamepad (joy_node läuft dort):
ros2 run joy joy_node

# Auf dem Roboter selbst testen (Gamepad direkt am Pi):
ros2 launch gubot_joy joystick.launch.py launch_joy_node:=true

# Standardfall: eingebunden aus gubot_bringup/launch/launch_all_real.launch.py
# mit launch_joy_node:=false (joy_node läuft remote).
```

| Argument | Standard | Bedeutung |
|---|---|---|
| `use_sim_time` | `false` | |
| `launch_joy_node` | `true` | `false`, wenn `joy_node` auf einem anderen Rechner läuft (z. B. Fernsteuerung über Tailscale/DDS — Standardfall in `launch_all_real.launch.py`). |
| `tilt_command_topic` | `/tilt_controller/commands` | Ziel-Topic für Tilt-Kommandos (umbiegbar für Sim-Adapter). |

Button-Mapping (Xbox-Controller) steht im Docstring von
`scripts/teleop__nerf_joystick.py`.
