# gubot_bringup

Bringup für den **echten** `gubot_one`-Roboter (Raspberry Pi): bindet die
Controller-Kette (`gubot_controller`), EKF (`gubot_localization`),
Joystick-Teleop ([`gubot_joy`](../gubot_joy/README.md)), optional RPLidar,
USB-Kamera und Gesichtserkennung (`face_tracker`) ein. Das Gazebo-Pendant ist
[`gubot_gazebo`](../gubot_gazebo/README.md).

## Inhalt

```
launch/launch_all_real.launch.py   # Haupt-Launch für echte Hardware
launch/camera.launch.py            # v4l2_camera (Standard-Kameratreiber)
launch/real_camera.launch.py       # usb_cam (Alternative, MJPEG-optimiert)
launch/rplidar.launch.py           # RPLidar-Treiber
launch/sentry.launch.py            # Sentry-Modus: Nav2 und optionale Gesichtsverfolgung
```

Joystick-Teleop (`joystick.launch.py` + `config/joystick.yaml` +
Nerf-Joystick-Node) lebt in einem eigenen Paket, siehe
[`gubot_joy/README.md`](../gubot_joy/README.md).

## Schnellstart auf dem Raspberry Pi

Zuerst [Firmware, Gerätepfade und Basisstart](../../HARDWARE.md#raspberry-pi)
prüfen. Aus dem gebauten Workspace in einer frischen Bash die Optionen ansehen.

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 launch gubot_bringup launch_all_real.launch.py --show-args
```

Der Basisstart benötigt den Pico. Standardmäßig lädt er das Blastermodell
ohne serielle Verbindung. EKF und Twist Mux laufen auf dem Pi.
Die Joystick-Teleop erwartet Gamepad-Daten vom Companion-PC. Das [Startskript](../gubot_utils/README.md)
aktiviert zusätzlich die Kamera.

## Launch-Argumente (`launch_all_real.launch.py`)

Der Antrieb startet gesperrt. Die [Fahrsperre](../../README.md#fahrsperre)
erfordert eine bewusste Rücksetzung und einen neuen Nullbefehl. Der reale
Controller-Manager verwaltet nur den Pico. Die optionale USB-Hardware hat
einen eigenen Controller-Manager im Namensraum `/nerf_hw`.

| Argument | Standard | Bedeutung |
|---|---|---|
| `check_hardware` | `true` | Prüft den erforderlichen Pico und je nach Start die Sensoren. Deaktivierte Prüfungen erzeugen keine simulierte Hardware. |
| `use_nerf_hardware` | `false` | Optionale USB-Anbindung. Bei fehlendem oder unzugänglichem Port bleibt sie deaktiviert. |
| `show_nerf_model` | `true` | Modell auch ohne serielle Anbindung anzeigen. |
| `launch_lidar` | `false` | RPLidar starten (kein Lidar standardmäßig verbaut). |
| `launch_camera` | `false` | Kamera starten (aktuell defekt/optional). |
| `camera_type` | `v4l2` | `v4l2` (→ `camera.launch.py`) oder `usb_cam` (→ `real_camera.launch.py`, MJPEG). |
| `auto_arm` | `false` | Nerf-System beim Start automatisch scharfschalten. **Vorsicht.** |
| `launch_face_tracker` | `false` | Gesichtserkennung starten (Bildquelle auf `/camera/image_raw` erforderlich, Start um 12 s verzögert). |
| `target_person` | `""` (leer) | Zielperson für Gesichtsverfolgung (leer = beliebige Person). |
| `allow_search` | `false` | Roboter darf rotieren, um ein Gesicht zu suchen. |

Beispiele:

```bash
# Mit RPLidar
ros2 launch gubot_bringup launch_all_real.launch.py launch_lidar:=true

# Mit Kamera (usb_cam/MJPEG) + Gesichtsverfolgung einer bestimmten Person
ros2 launch gubot_bringup launch_all_real.launch.py \
  launch_camera:=true camera_type:=usb_cam \
  launch_face_tracker:=true target_person:=max allow_search:=false
```

## Sentry-Modus (`sentry.launch.py`)

Ergänzt einen laufenden Basisstart um Nav2 und optional den Face Tracker.
Der Launch enthält keine automatische Schussfunktion. Die Kamera im
Basisstart aktivieren und den Tracker nur einmal starten.

Prioritäten (twist_mux): Joystick 100 > Tracker 20 > Nav2 10 — der
Tracker übersteuert Nav2, der Joystick übersteuert alles.

Voraussetzung (echte Hardware):

```bash
ros2 launch gubot_bringup launch_all_real.launch.py \
    launch_lidar:=true launch_camera:=true use_nerf_hardware:=false
```

| Argument | Standard | Bedeutung |
|---|---|---|
| `slam` | `false` | `false`: AMCL gegen gespeicherte Karte. `true`: slam_toolbox (Online-Mapping). |
| `map` | `gubot_navigation/maps/test_area.yaml` | Karten-YAML für AMCL (nur `slam:=false`). |
| `use_sim_time` | `false` | `true` in der Gazebo-Simulation. |
| `target_person` | `""` (leer) | Zu verfolgende Person (leer = beliebiges Gesicht). |
| `image_topic` | `/camera/image_raw` | Eingangs-Bildtopic für `detect_face`. |
| `launch_face_tracker` | `true` | Gesichtsverfolgung starten (`false` = nur Nav2). |

```bash
ros2 launch gubot_bringup sentry.launch.py
ros2 launch gubot_bringup sentry.launch.py slam:=true
ros2 launch gubot_bringup sentry.launch.py target_person:=Marco

# In der Simulation (nach gubot_gazebo/simulation.launch.py):
ros2 launch gubot_bringup sentry.launch.py use_sim_time:=true slam:=true
```

Alle Nav2-Details (Argumente, Parameter, AMCL-Erklärung) stehen in
[`gubot_navigation/README.md`](../gubot_navigation/README.md).

## Kamera separat

```bash
# v4l2_camera (Standard, YUYV, 320x240 @10fps) -> /camera/image_raw
ros2 launch gubot_bringup camera.launch.py

# usb_cam (MJPEG, 320x240 @10fps) -> /camera/image_raw
ros2 launch gubot_bringup real_camera.launch.py
ros2 launch gubot_bringup real_camera.launch.py camera_namespace:=my_camera
```

## RPLidar separat

```bash
ros2 launch gubot_bringup rplidar.launch.py
```

Serial-Port ist zentral in `launch/preflight.py` definiert
(`/dev/serial/by-path/platform-fd500000.pcie-pci-0000:01:00.0-usb-0:1.3:1.0-port0`).
**Achtung:** der `by-path`-Name kodiert die physische USB-Buchse am Pi —
Lidar immer in dieselbe Buchse stecken, sonst Pfad anpassen.

## Pre-Flight Hardware-Checks (`launch/preflight.py`)

Bei aktiver Prüfung verhindert ein fehlendes Pflichtgerät den Start.
Der optionale Pro Micro darf fehlen. Beispiel für ein fehlendes Lidar-Gerät

```
PRE-FLIGHT CHECK FAILED: Lidar (RPLidar) not found on expected port.
  expected:      /dev/serial/by-path/platform-fd500000...port0
  found instead: (none — is it plugged in / powered?)
```

| Gerät | Erwarteter Pfad | Geprüft von |
|---|---|---|
| Antrieb (Pico) | `/dev/serial/by-id/usb-Raspberry_Pi_Pico_50443405786ACA1C-if00` | `launch_all_real` (immer) |
| Nerf (Pro Micro) | `/dev/serial/by-id/usb-Arduino_LLC_Arduino_Leonardo-if00` | Nur bei angeforderter USB-Anbindung. Fehlender Zugriff deaktiviert das Modul. |
| Lidar (RPLidar) | `/dev/serial/by-path/...usb-0:1.3:1.0-port0` | `rplidar.launch.py` |
| Kamera | `/dev/video0` | `camera.launch.py` / `real_camera.launch.py` |

`check_hardware:=false` überspringt Vorprüfungen. Die Treiber benötigen
weiterhin die echten Geräte. [USB-Pfade](../../HARDWARE.md#raspberry-pi)
auch im Modell und in den Controllern abgleichen.

## Nützliche Introspektions-Befehle

```bash
ros2 topic echo /joy
ros2 topic echo /cmd_vel_joy
v4l2-ctl --list-devices          # Kamera-Device-Pfad prüfen
ls -l /dev/serial/by-path/       # Lidar-Port prüfen
```
