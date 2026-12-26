# Gubot – Hardware und Firmware

| Was hat sich geändert? | Was wird aktualisiert? |
|---|---|
| ROS-Pakete, Launch-Dateien, URDF oder Parameter | [Workspace auf dem Raspberry Pi](#raspberry-pi). Die Controller behalten ihre Firmware. |
| Antrieb, Encoder, IMU oder Watchdog im Mikrocontroller | [Pico flashen](#pico-flashen) |
| Firmware des optionalen Blasters | [Pro Micro prüfen und flashen](#pro-micro). Zuerst die Boardvariante klären. |
| Nur Dashboard oder Gazebo auf dem PC | [Windows-Start](README.md). Kein Upload auf den Roboter nötig. |

**Für Gubot kein `just flash` ausführen.** Das alte [Docker-Rezept](docker/justfile) stoppt alle laufenden Container und ist für einen anderen Mikrocontroller vorgesehen.

Der Raspberry Pi ist der Linux-Rechner für ROS 2 Humble. Der **Pico** ist ein separater Mikrocontroller für den Mecanum-Antrieb. Das optionale **Pro-Micro-Modul** hat eine eigene Firmware. Ein ROS-Build oder ein [Docker-Update](docker/README.md) flasht keines der Boards. Bei Protokolländerungen Host und betroffene Firmware gemeinsam versionieren.

## Vor dem Flashen

1. Roboter gegen Bewegung sichern. Magazin und Darts entfernen. ROS-Start, Autostart und serielle Monitore beenden. Am Pi gegebenenfalls `systemctl status gubot.service` prüfen. Wenn dieser Dienst läuft, vor der Wartung mit `sudo systemctl stop gubot.service` anhalten. Das Dashboard allein zu schließen reicht nicht.
2. Akku und externe Versorgung trennen. Treiber, ESCs und Servos vom zu programmierenden Board abstecken. Rückspeisung über Signal- oder Versorgungsleitungen ausschließen. Zum Flashen nur das einzelne Board über ein USB-Datenkabel am Windows-PC anschließen. Am aktuellen Aufbau gibt es keinen separaten physischen Not-Aus für den Blaster.
3. Boardbeschriftung, Platinenrevision, Spannung, Takt, Verkabelung und bisher funktionierende Firmware festhalten. Vor dem Neubau vorhandene funktionierende UF2/HEX-Dateien außerhalb von `.pio` sichern. Der Build kann sie überschreiben. Ohne gesicherten Stand ist eine Rückkehr zur installierten Version ungewiss.
4. [PlatformIO Core](https://docs.platformio.org/en/latest/core/installation/index.html) oder die PlatformIO-Erweiterung mit integriertem Core und Git installieren. Der erste Build braucht Internetzugriff. In **derselben PowerShell** im Windows-Projekt arbeiten. Die folgenden Builds benötigen kein angeschlossenes Board.

```powershell
Set-Location 'C:\GIT\ros\gubot'
$pio = Join-Path $HOME '.platformio\penv\Scripts\pio.exe'
if (!(Test-Path $pio)) { $pio = (Get-Command pio -ErrorAction Stop).Source }
& $pio --version
git rev-parse HEAD
git status --short
& $pio device list
```

Die Portliste einmal ohne und einmal mit Board vergleichen. Bei mehreren möglichen Geräten abbrechen. Windows und WSL dürfen das Gerät nicht gleichzeitig beanspruchen. Der Upload ist ein eigener Schritt nach einem erfolgreichen [PlatformIO-Build](https://docs.platformio.org/en/latest/core/userguide/cmd_run.html).

## Pico flashen

1. Das Projekt verwendet einen Raspberry Pi Pico mit RP2040 und dem Arduino-Core von Earle Philhower. [Buildprofil](src/mecanum_pico/pico_firmware/platformio.ini) und [Pinbelegung](#pinbelegung) mit der Platine abgleichen.
2. Firmware bauen und die Prüfsumme für das Wartungsprotokoll aufheben.

```powershell
$pico = '.\src\mecanum_pico\pico_firmware'
& $pio run -d $pico -e pico
if ($LASTEXITCODE -ne 0) { throw 'Pico-Build fehlgeschlagen' }
$uf2 = Join-Path $pico '.pio\build\pico\firmware.uf2'
Get-FileHash -Algorithm SHA256 -LiteralPath $uf2 -ErrorAction Stop
Resolve-Path $uf2
```

3. USB abziehen. **BOOTSEL** am Pico gedrückt halten, USB anschließen und die Taste loslassen, sobald das Laufwerk **RPI-RP2** erscheint. Bei fehlendem Laufwerk Kabel und Board überprüfen.
4. Nur die soeben geprüfte `firmware.uf2` im Explorer auf **RPI-RP2** kopieren. Der Pico startet automatisch neu und das Laufwerk verschwindet. Das ist der [UF2-Ablauf von Raspberry Pi](https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html). Keine ELF- oder BIN-Datei umbenennen.
5. Mit `& $pio device list` den neuen COM-Port ermitteln. Den [seriellen Test](#serieller-test) durchführen. Bleibt der Port aus, Bootmodus verlassen, Kabel prüfen und bei Bedarf die gesicherte UF2 über BOOTSEL zurückspielen.

## Pro Micro

1. **Vor dem Upload anhalten, bis die Variante feststeht.** Im Roboter ist ein Pro Micro verbaut. Das [Projektprofil](src/nerf_launch_system/firmware/nerf_micro/platformio.ini) ist für den [Arduino Leonardo mit ATmega32U4 und 16 MHz](https://docs.platformio.org/en/latest/boards/atmelavr/leonardo.html) eingerichtet. Der USB-Name allein belegt keine Kompatibilität. Aufdruck, Herstellerunterlagen, 5-V-/16-MHz-Ausführung, Pinzuordnung und passenden Bootloader prüfen. Bei 3,3 V/8 MHz oder ungeklärter Variante den Upload auslassen. [Varianten beim Pro Micro](https://learn.sparkfun.com/tutorials/pro-micro--fio-v3-hookup-guide).
2. Den Build kann man auch ohne angeschlossene Hardware prüfen.

```powershell
$micro = '.\src\nerf_launch_system\firmware\nerf_micro'
& $pio run -d $micro -e leonardo
if ($LASTEXITCODE -ne 0) { throw 'Leonardo-Build fehlgeschlagen' }
$hex = Join-Path $micro '.pio\build\leonardo\firmware.hex'
Get-FileHash -Algorithm SHA256 -LiteralPath $hex -ErrorAction Stop
```

3. Nur bei bestätigter Kompatibilität das isolierte Board anschließen, die Portliste vergleichen und den Monitor geschlossen lassen. Der folgende Befehl **überschreibt die Firmware**. PlatformIO verwendet dabei das Projekt aus Schritt 2.

```powershell
& $pio device list
$port = Read-Host 'Eindeutig ermittelter COM-Port des Pro Micro'
if ($port -notmatch '^COM[0-9]+$') { throw 'COM-Port prüfen' }
& $pio run -d $micro -e leonardo -t upload --upload-port $port
if ($LASTEXITCODE -ne 0) { throw 'Upload fehlgeschlagen. Board und Bootloader prüfen.' }
```

4. Nach dem Neustart den Port erneut bestimmen. Er kann sich beim Wechsel zwischen Bootloader und Anwendung ändern. Bei Fehlern Geräte-Manager, Kabel, Portbelegung und Bootloader des konkreten Boards prüfen. Keine fremden Boardprofile ausprobieren. Für den Rückweg den gesicherten, zum Board passenden Stand mit dem dafür vorgesehenen Upload-Verfahren verwenden.
5. Den folgenden Test nur mit abgesteckten Aktoren durchführen. Die installierte Version vor diesem Update ist unbekannt.

## Serieller Test

Beide Projekte verwenden 115200 Baud. Nach jedem Neustart nur das geprüfte Board anschließen. Den aktuellen Port auswählen, jede Abfrage einzeln mit Enter senden und den Monitor danach mit Strg+C schließen.

```powershell
& $pio device list
$port = Read-Host 'Aktueller COM-Port des einzelnen Boards'
if ($port -notmatch '^COM[0-9]+$') { throw 'COM-Port prüfen' }
& $pio device monitor --port $port --baud 115200 --eol LF
```

| Board | Eingabe | Erwartete Antwort |
|---|---|---|
| Pico | `p` und danach `b` | `0` und danach `115200` |
| Pico | `e` | `e` und vier Zähler in der Reihenfolge FL, FR, RL, RR |
| Pico | `i` | Sechs Messwerte. `IMU_ERROR` bei fehlender oder fehlerhafter IMU. Vor dem Fahrbetrieb klären. |
| Pro Micro | `STATUS` | `STATUS: DISARMED` nach dem Start |

Bei fehlender oder unerwarteter Antwort Versorgung getrennt lassen und die [Pico-Firmware](src/mecanum_pico/pico_firmware/src/main.cpp) bzw. [Pro-Micro-Kommunikation](src/nerf_launch_system/firmware/nerf_micro/lib/Comms/Comms.cpp) abgleichen. Diese Abfragen prüfen die Kommunikation. Sie belegen weder mechanischen Stillstand noch korrekte Drehrichtungen. Kein Freigabe-, Fahr- oder Schussbefehl gehört zum Flash-Test.

## Pinbelegung

Die Werte bezeichnen **GP-Nummern** im [Pico-Quellcode](src/mecanum_pico/pico_firmware/include/board_config.h). Der hintere Treiber und die hinteren Encoder sind dort als reserviert vermerkt. Vor dem Anschließen die reale Verdrahtung kontrollieren.

| Rad | PWM | IN1 | IN2 | Encoder A | Encoder B |
|---|---:|---:|---:|---:|---:|
| FL vorne links | 3 | 4 | 5 | 22 | 21 |
| FR vorne rechts | 6 | 7 | 8 | 11 | 10 |
| RL hinten links, reserviert | 12 | 13 | 14 | 15 | 20 |
| RR hinten rechts, reserviert | 26 | 27 | 28 | 0 | 1 |

Die ICM-20948 nutzt SPI0 mit MISO GP16, CS GP17, SCK GP18 und MOSI GP19. Am [Pro Micro](src/nerf_launch_system/firmware/nerf_micro/include/Config.h) sind D2 und D3 für die beiden ESCs, D9 für den 360°-Schieber und D10 für den Neigungsservo vorgesehen. Die horizontale Drehung übernimmt das Mecanum-Fahrwerk.

**Encoder prüfen.** Bei isolierter Motorversorgung und betriebsbereiten
Encodern den Zählerstand mit `e` lesen. Jedes Rad einzeln von Hand genau
eine Umdrehung drehen, erneut `e` lesen und Differenz sowie Kanal
protokollieren. Das [Gubot-Xacro](src/gubot_description/urdf/ros2_control_hardware.xacro)
verwendet 3436 Zählschritte je Radumdrehung. Das separate Pico-Beispiel
verwendet 1440. Beide Angaben sind Konfigurationswerte. Bei Abweichungen
Zuordnung, Flankenauswertung und Getriebe vor dem Fahrbetrieb klären.

## Raspberry Pi

Für den Raspberry Pi 4 steht alternativ das [ARM64-Basisimage mit automatischem Deployment und Rollback](docker/README.md) bereit. Bei Docker-Betrieb entfällt der native ROS-Build auf dem Pi. Nur einen Startweg gleichzeitig verwenden.

1. Am Pi in den **tatsächlichen Workspace mit `src/`** wechseln. Auf dem Zielsystem Modell, Betriebssystem, USB-Geräte und Autostart prüfen. Die Befehle setzen eine eingerichtete ROS-2-Humble-Umgebung voraus.

```bash
tr -d '\0' </proc/device-tree/model
echo
uname -m
dpkg --print-architecture
cat /etc/os-release
ls -l /dev/serial/by-id/
id
systemctl status gubot.service
```

2. Die Pfade in [preflight.py](src/gubot_bringup/launch/preflight.py) vergleichen. Der Pico ist erforderlich. Das optionale USB-Modul bleibt standardmäßig deaktiviert. Der Anschluss des Pro Micro am Pi ist am Gerät zu bestätigen.

| Board | Erwarteter Name unter `/dev/serial/by-id/` |
|---|---|
| Pico | `usb-Raspberry_Pi_Pico_50443405786ACA1C-if00` |
| Pro Micro | `usb-Arduino_LLC_Arduino_Leonardo-if00` |

Bei Abweichungen die tatsächliche Identität und Lese-/Schreibrechte am aufgelösten Gerät prüfen. Pfade in Preflight, [Modell-Launch](src/gubot_description/launch/load_urdf.launch.py), [Xacro](src/gubot_description/urdf/ros2_control_hardware.xacro) und [Controller-Launch](src/gubot_controller/launch/controller.launch.py) gemeinsam abgleichen. Wechselnde `ttyACM`-Nummern vermeiden. `check_hardware:=false` stellt keine Ersatzhardware bereit.

3. Bei installiertem ROS und vorhandenen Paketabhängigkeiten den passenden Quellstand bauen. In einer frischen Bash jeden Schritt nur nach Erfolg des vorherigen ausführen. `--show-args` listet Argumente, ohne die Treiber zu starten.

```bash
source /opt/ros/humble/setup.bash
colcon build --symlink-install --packages-up-to gubot_bringup nerf_launch_system
source install/setup.bash
ros2 launch gubot_bringup launch_all_real.launch.py --show-args
```

4. Erst nach den Prüfungen und ohne zweiten Dienst oder Container den [Basisstart](src/gubot_bringup/README.md) testen. Aktorversorgung weiterhin getrennt halten. Dieser Befehl öffnet den Pico-Port.

```bash
ros2 launch gubot_bringup launch_all_real.launch.py \
  check_hardware:=true use_nerf_hardware:=false auto_arm:=false \
  launch_camera:=false launch_lidar:=false launch_face_tracker:=false
```

5. In einer zweiten Bash mit demselben ROS-Setup `ros2 control list_controllers` und `ros2 topic echo /joint_states --once` prüfen. Der Antrieb bleibt gesperrt. Mit Strg+C beenden. Erst nach Abschluss der Wartung einen zuvor laufenden Dienst wieder starten. Die mitgelieferte [Dienstvorlage](src/gubot_utils/autostart/gubot.service) aktiviert zusätzlich Kamera und Gesichtserkennung. Bei Fehlern zuerst Logs, Portrechte, Firmwarestand und Autostart prüfen. Vor einem Rollback den laufenden Prozess beenden und den passenden bisherigen Host- und Firmwarestand wiederherstellen.

Die [Fahrsperre und Zeitgrenzen](README.md#fahrsperre) gelten auch nach einem Update. Die 250 ms im Pico und 500 ms im ROS-Controller sind Softwarefristen. Die tatsächliche Bremszeit muss am gesicherten Aufbau gemessen werden. Diese Anleitung endet vor der Freigabe der Aktoren.
