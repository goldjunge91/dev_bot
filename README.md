# Gubot

**[Hardware und Firmware – Schritt für Schritt flashen](HARDWARE.md)** · [Docker – Gazebo-Simulation, Pi 4, Deployment und Rollback](docker/README.md)

## Gubot unter Windows mit WSL 2

**Gubot-Simulation.cmd** startet den Build und danach Gazebo Fortress, RViz
und das Dashboard unter Ubuntu-22.04 mit ROS 2 Humble. Zum Beenden im
Startfenster Strg+C drücken. Es darf nur eine Instanz gleichzeitig laufen.

Die Windows-Kopie ist die Quelle. Der verwaltete Linux-Cache unter
`~/.local/share/gubot/windows-sim` wird beim Start aus `src` aktualisiert.
Eigene Änderungen nur im Windows-Projekt speichern. Der Starter verwendet
ROS-Domäne 181, localhost und eine eigene Gazebo-Partition. Benötigt werden
WSLg, rsync, colcon, PyQt5 und die ROS-Abhängigkeiten des Projekts.

- Im fokussierten Dashboard fährt W/S vorwärts und rückwärts, Q/E seitwärts
  und A/D dreht. Bei Fokusverlust oder STOP MOTION anhalten, Tasten loslassen
  und RE-ENABLE MOTION anklicken. Die Anzeige zeigt IMU und EKF-Geschwindigkeit.
- Die Simulation enthält den Blaster standardmäßig. Für die Variante ohne
  Blaster `Gubot-Simulation.cmd use_nerf_hardware:=false` starten. In Gazebo
  verwendet die Option ausschließlich das simulierte ros2_control-System.
  Die beiden Schwungräder sind separate Simulationsgelenke. Gubots bisherige
  Neigungsgrenzen von ±0,52 rad bleiben erhalten.
- Unter **Xbox controller** schaltet LB + RB nach drei Sekunden die Animation
  frei oder sperrt sie. LB und RB einzeln ändern die Neigung, RT simuliert
  einen Schuss und das Steuerkreuz sperrt den Blaster. Alle Tasten stehen
  in der [Dashboard-Anleitung](src/robot_dashboard/README.md).
- **Karte & Ziele** zeigt die laufende SLAM-Karte. Freie Zellen anklicken
  und **Ziel anfahren** für den zuletzt gesetzten Punkt wählen. **Speichern**
  legt YAML und PGM unter `~/GubotMaps` in Ubuntu ab. Für AMCL und **Laden**
  mit `Gubot-Simulation.cmd navigation:=map` starten. Ohne Navigation
  startet `Gubot-Simulation.cmd navigation:=off` die bisherige Simulation.
- **Gesichtserkennung** zeigt das markierte Kamerabild im Stand.
  **Patrouille** zeigt dieselbe Erkennung beim Fahren. Zuerst mindestens
  zwei Wegpunkte unter **Karte & Ziele** setzen. Erst **Start**
  setzt den Roboter in Bewegung. [Bedienung und Grenzen](docs/gesichtserkennung-und-patrouille.md)
  beschreiben auch die Pause bei ausbleibenden Bildern.
  Für reine manuelle Fahrt lässt sich der Gazebo-Sensor mit `use_camera:=false`
  abschalten. Externe Navigation oder gubot_joy benötigen `dashboard:=false`,
  da das Dashboard alle Fahrquellen über `/gubot_sim/manual` koordiniert.
- Der reale Start über launch_all_real lädt standardmäßig nur das feste
  Blaster-Modell. Der Fahr-Pico bleibt erforderlich. Die optionale USB-
  Anbindung ist getrennt und verwendet weiter die native Gubot-Firmware.
  Ein fehlender oder unzugänglicher Arduino wird beim Start übersprungen.
  Bei aktivierter USB-Anbindung läuft der optionale Treiber in einem
  eigenen Prozess unter `/nerf_hw/controller_manager`. Der Fahrprozess
  erhält ausschließlich das Pico-Interface.

### Fahrsperre

Der reale Fahrcontroller startet mit gesetzter Sperre. Alle Fahrquellen
laufen am selben Controller zusammen. Ein Stopp auf
`/mecanum_drive_controller/stop` (`std_msgs/msg/Empty`) sperrt auch Befehle
außerhalb von `twist_mux`. Nach einer bewussten Rücksetzung über den Dienst
`/mecanum_drive_controller/reset_stop` (`std_srvs/srv/Trigger`) wartet der
Controller auf einen neuen Nullbefehl. Vorherige Fahrbefehle verwirft er.
Eine erfolgreiche Antwort bestätigt die Rücksetzung der Bedienersperre.
Sie bestätigt weder den mechanischen Stillstand noch die Fahrbereitschaft.

Das Steuerkreuz am realen Gamepad fordert den Stopp an und entzieht dem
optionalen Modul die Freigabe. Bleiben zuvor empfangene Gamepad-Nachrichten
aus, fordert der Joystick-Knoten ab 250 ms ebenfalls beide Stopps an.
Der Wert entspricht fünf
ausbleibenden Meldungen bei den konfigurierten 20 Hz. Der Knoten verlangt
danach eine neutrale Eingabe. In Gazebo steuert das Dashboard über
`/gubot_sim/stop` eine zusätzliche Sperre. **RE-ENABLE MOTION** hebt nur
diese auf. Die Sperre des Bedieners bleibt unabhängig davon bestehen.

### Grenzen der Hardwareprüfung

Der Controller setzt bei einem vollständigen Nullbefehl alle vier
Radsollwerte ohne Beschleunigungsrampe auf null. Der Fahr-Pico setzt beim
Empfang dieses Befehls die PWM zurück. Bleiben neue serielle Motorbefehle
aus, prüft die Firmware eine Frist von 250 ms. Bei ausbleibendem ROS-Befehl
greift im Controller eine eigene Frist von 500 ms. Keine dieser Fristen
beschreibt die gemessene Zeit bis zum mechanischen Stillstand. Die Treiber
verwerfen veraltete Befehle und melden fehlende Blaster-Rückmeldung als
unbekannt. Eine Antwort der Firmware bestätigt nur deren internen Zustand.
Die tatsächliche Bewegung der Mechanik wird damit nicht gemessen.

Die Änderungen an den Mikrocontrollern wirken erst mit der passenden
Firmware auf den Boards. Die hinteren Motor- und Encoder-Pins in
[`board_config.h`](src/mecanum_pico/pico_firmware/include/board_config.h)
sind reserviert. Der [Hosttest](src/mecanum_pico/pico_firmware/test/test_stop_host.sh)
prüft Pinüberschneidungen, Stopp und Watchdog. Verkabelung, Drehrichtungen,
USB-Verbindung des Pro Micro und eine physische Abschaltung bleiben am
Gerät zu prüfen. Das Dashboard bietet keinen physischen Not-Aus.

---


| **Motor**                                                              |                                      |
| ---------------------------------------------------------------------- | ------------------------------------ |
| L-Typ GM3865-520 12V DC Motor mit Encoder                              |                                      |
| ---------------------------------------------------------------------- | ------------------------------------ |
| Motorspannung:                                                         | 12 V                                 |
| Sperrmoment:                                                           | 10 kg*cm                             |
| Nenndrehmoment:                                                        | 4,4 kg*cm                            |
| Drehzahl vor Getriebe:                                                 | 12.000 U/min                         |
| Drehzahl nach Getriebe:                                                | 300 U/min                            |
| Übersetzungsverhältnis:                                                | 1:40                                 |
| Nennleistung:                                                          | 6 W                                  |
| Sperrstrom:                                                            | 4 A                                  |
| Nennstrom:                                                             | 0,5 A                                |
| Encodertyp:                                                            | AB Phasen-inkremental-Hall-Encoder   |
| Anzahl der Magnetringlinien:                                           | 11 zeilig                            |
| Encoder-Versorgungsspannung:                                           | 3,3 V                                |
| Schnittstellentyp:                                                     | PH2.0-6P                             |
| Funktion:                                                              | MCU kann Signalimpulse direkt lesen. |

## Encoder am Antrieb

Die Reihenfolge der A- und B-Signale liefert die Drehrichtung. Für die
Umrechnung in Radumdrehungen zählt die Zahl der ausgewerteten Flanken
pro **Radumdrehung**. Das frühere Rechenbeispiel mit 40 × 11 × 4 ergibt
1760. Im [Gubot-Xacro](src/gubot_description/urdf/ros2_control_hardware.xacro)
steht `enc_counts_per_rev=3436`. Dieser Wert muss am eingebauten Antrieb
geprüft werden. Siehe [Pinbelegung und Messung](HARDWARE.md#pinbelegung).

## Motor Wiring

![Motor Wiring](src/gubot_one/Motor_wiring.png)

| **IMU**                                                               |                                      |
| --------------------------------------------------------------------- | ------------------------------------ |
| ICM-20948 9-Achsen-Bewegungssensormodul (9-DoF)                       |                                      |
| --------------------------------------------------------------------- | ------------------------------------ |
| Versorgungsspannung (VCC):                                            | 1,8 V - 3,6 V                        |
| Messbereich Beschleunigungssensor:                                    | ±2g, ±4g, ±8g, ±16g                  |
| Messbereich Gyroskop:                                                 | ±250, ±500, ±1000, ±2000 dps         |
| Messbereich Magnetometer:                                             | ±4900 µT                             |
| Schnittstelle:                                                        | I2C / SPI                            |
| I2C-Adresse (AD0 LOW):                                                | 0x68                                 |
| I2C-Adresse (AD0 HIGH):                                               | 0x69                                 |
| Auflösung:                                                            | 16-Bit ADCs                          |
| Funktionen:                                                           | DMP, Temperatursensor, Interrupt-Pin |

## Beschreibung des IMU-Moduls

Das ICM-20948 ist ein hocheffizientes 9-Achsen-Bewegungssensormodul, das einen 3-Achsen-Beschleunigungssensor, ein 3-Achsen-Gyroskop und ein 3-Achsen-Magnetometer kombiniert. Dank der integrierten Digitalen Bewegungsverarbeitung (DMP) liefert es präzise Orientierungsdaten wie Quaternionen und Euler-Winkel.

### Pin-Belegung

* **VCC/GND**: Spannungsversorgung (1,8V-3,6V) und Masse.
* **SCL/SDA**: I2C-Schnittstelle (Clock/Data).
* **NCS**: SPI Chip Select (auf HIGH für I2C-Modus).
* **AD0**: Adressauswahl für I2C (GND=0x68, VCC=0x69).
* **INT**: Interrupt-Ausgang für Datenbereitschaft oder Bewegungserkennung.
* **FSY**: Frame-Synchronisation für externe Triggerung.
* **ACL/ADA**: Hilfs-I2C-Bus für zusätzliche Sensoren.

> [!IMPORTANT]
> Das Modul ist für 3,3V-Systeme ausgelegt. Bei Verwendung mit 5V-Systemen ist ein Pegelwandler erforderlich.

## Raspberry Pi

[USB-Geräte prüfen, ROS 2 bauen und den Basisstart testen](HARDWARE.md#raspberry-pi).
Das Gamepad wird im Standardaufbau vom Companion-PC eingelesen.
Siehe [Joystick und Teleop](src/gubot_joy/README.md).
