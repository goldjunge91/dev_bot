# gubot_one

ROS 2 Humble + Gazebo (Ignition Fortress) Roboter-Projekt: 4-Rad-Mecanum-
Antrieb, IMU, Kamera, optionaler Nerf-Dart-Launcher. Läuft simuliert
(WSL2/PC) und auf echter Hardware (Raspberry Pi + Companion-PC über
Tailscale).

`gubot_one` ist ein **Metapaket** (nach dem Muster von `rosbot_ros`), das
nur die Abhängigkeiten der sechs Einzelpakete bündelt. Jedes Paket hat sein
eigenes README mit Startbefehlen, Launch-Argumenten und Beispielen:

| Paket | Inhalt | README |
|-------|--------|--------|
| `gubot_description`  | URDF/Xacro, Meshes, RViz-Configs, `load_urdf.launch.py` | [→](../gubot_description/README.md) |
| `gubot_controller`   | ros2_control-Bringup: `controller.launch.py`, `controllers.yaml`, `twist_mux.yaml` | [→](../gubot_controller/README.md) |
| `gubot_gazebo`       | Simulation: `simulation.launch.py`, Welten, Bridge-Configs — **Haupt-Einstieg für die Sim** | [→](../gubot_gazebo/README.md) |
| `gubot_localization` | EKF (`robot_localization`): `ekf.launch.py`, `ekf.yaml` | [→](../gubot_localization/README.md) |
| `gubot_bringup`      | Echter Roboter: `launch_all_real.launch.py`, Joystick, Kamera, LiDAR — **Haupt-Einstieg für Hardware** | [→](../gubot_bringup/README.md) |
| `gubot_utils`        | Teleop-Skripte, Autostart-Service, CycloneDDS-Configs, Setup-Skripte | [→](../gubot_utils/README.md) |

## Installation und Start

Die Befehle gelten ab dem Workspace mit `src/` unter ROS 2 Humble.
Für den PC mit Gazebo Fortress siehe [Windows und WSL 2](../../README.md)
sowie [gubot_gazebo](../gubot_gazebo/README.md).

Für den Raspberry Pi zuerst [Hardware, Firmware und USB-Pfade](../../HARDWARE.md)
prüfen. Der Antrieb nutzt [mecanum_pico](../mecanum_pico/README.md).
Der zweite Mikrocontroller ist optional. Beide Firmwareprojekte verwenden
PlatformIO. Der ROS-Build aktualisiert ausschließlich die Hostsoftware.

Nach dem Build lässt sich der Basisstart ohne Gerätezugriff prüfen.

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 launch gubot_bringup launch_all_real.launch.py --show-args
```

## Netzwerk: PC ↔ Pi über Tailscale

Companion-PC und Raspberry Pi kommunizieren ausschließlich über ein
Tailscale-VPN (vermeidet Routing-Konflikte im lokalen WLAN). CycloneDDS-
Konfiguration, Setup-Skripte und Env-Variablen:
[`gubot_utils/README.md`](../gubot_utils/README.md#cyclonedds-über-tailscale-pc--pi).

<details>
<summary>Ersteinrichtung Tailscale + Netzwerk (einmalig, pro Rechner)</summary>

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo systemctl enable --now tailscaled
sudo tailscale up
sudo tailscale set --ssh   # SSH über Tailscale vom Companion-PC zum Pi
```

Prüfen:

```bash
tailscale status
tailscale ip
ip addr show tailscale0
sudo systemctl status tailscaled --no-pager
```

Vor Änderungen am Netzwerk auf dem jeweiligen Rechner mit `ip address`,
`ip route` und `tailscale status` die tatsächlich vorhandenen Schnittstellen
prüfen. Die Adressen der Peers in den Cyclone-DDS-Dateien müssen zu diesem
Aufbau passen. Bei einer SSH-Sitzung Änderungen an Routing und WLAN nur
mit gesichertem lokalem Zugang vornehmen.

Für die optionale USB-Kamera das Video-Gerät und die Rechte prüfen.

```bash
v4l2-ctl --list-devices
ls -l /dev/video*
id
```

</details>

## Abhängigkeiten

Für den aktuellen Mecanum-Antrieb entfällt die frühere manuelle Installation
von `diffdrive_arduino`. Die Paketabhängigkeiten stehen in den jeweiligen
`package.xml`-Dateien, darunter [mecanum_pico](../mecanum_pico/package.xml).
