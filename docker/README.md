# Gubot mit Docker

Im Projektverzeichnis wählt `python docker/gubot.py` mit `sim` die Simulation
und mit `pi` den Raspberry Pi 4. Unter Linux gegebenenfalls `python3` verwenden.
Python 3.9+, Docker mit Linux-Containern, Buildx und das Compose-Plugin
werden für lokale Builds und Integrationstests benötigt.

## Simulation auf dem PC

Das [AMD64-Image](Dockerfile.simulation) enthält Humble, Gazebo Fortress,
Mecanum-Antrieb, Blastermodell, Dashboard, RViz, SLAM und Nav2.
Die [Simulation](compose.simulation.yaml) verwendet ein internes Docker-Netz,
ROS-Domäne 181 und nur lokale ROS-Kommunikation. Es werden keine Geräte
durchgereicht. Die Kamera liefert simulierte Bilder.

```powershell
python docker/gubot.py sim build
python docker/gubot.py sim test
python docker/gubot.py sim start
python docker/gubot.py sim status
python docker/gubot.py sim logs
python docker/gubot.py sim stop
```

`start` wartet auf die Simulationsuhr, alle vier Radgelenke und EKF-Odometrie.
Standardmäßig läuft Gazebo ohne Fenster und Kamera. Bei Änderungen am Code
erneut bauen. Für Docker Desktop ist `sim build --builder desktop-linux` möglich.

Mit lokalem X11-Socket unter Linux startet `python3 docker/gubot.py sim start --gui`
Gazebo, RViz, Dashboard, Kamera und Navigation im SLAM-Modus. Dafür müssen
`DISPLAY` und bei Cookie-Anmeldung `XAUTHORITY` auf dem Docker-Host gesetzt
sein. Nur einer vertrauenswürdigen Anwendung X11-Zugriff geben. Unter Windows
ist [Gubot-Simulation.cmd](../Gubot-Simulation.cmd) der native WSL-Start für die GUI.

Der [AMD64-Runner](../.github/workflows/simulation.yml) führt `sim test` in
kurzlebigen Containern aus. Er prüft erst Abhängigkeiten und Launch-Argumente,
dann Seitwärtsfahrt, Stoppsperre und Reset in Gazebo. Ein virtueller Bildschirm
ermöglicht den Test der GUI-Knoten mit Kamerabild, Scan, Karte und aktivem
Nav2-Controller. Das Simulationsimage bleibt lokal auf dem jeweiligen Rechner.

## Raspberry Pi 4

Das Profil [pi4](pi4/) baut ein versioniertes **Linux-ARM64-Image für ROS 2 Humble**.
Der [GitHub-Workflow](../.github/workflows/pi4.yml) baut und testet auf
einem nativen ARM64-Runner. `ship.py deploy --run-id …` überträgt das
geprüfte Ergebnis per SSH und wechselt erst nach den Vorprüfungen den Container.
Ohne Run-ID baut das Skript lokal.
Bei fehlgeschlagenem Start wird der bisher laufende Stand wiederhergestellt.
Eine Registry ist dafür nicht erforderlich.

Das [Pi-4-Dockerfile](pi4/Dockerfile) baut das Image. Die
[Compose-Datei](compose.gubot_one.yaml) legt das Laufzeitprofil fest.
Den Wechsel über `pi deploy` ausführen. Ein direktes `compose up` würde
Vorprüfung, exklusive Gerätenutzung und Rollback umgehen.

## Was auf dem Pi läuft

| Bestandteil | Verhalten |
|---|---|
| Antrieb | `gubot_bringup launch_all_real.launch.py` mit echtem Pico, Hardwareprüfung, Mecanum-Controller, IMU, Joint States, EKF und Twist Mux |
| Bedienung | Joystickdaten vom Companion-PC über ROS-Domäne 0 und Cyclone DDS |
| Blaster | Modell sichtbar, keine USB-Freigabe, `auto_arm:=false` |
| Zusätzliche Funktionen | Kamera, Lidar und Gesichtserkennung bleiben aus. Nav2, SLAM, Gazebo, Dashboard und RViz gehören nicht zu diesem Basisprofil. |
| Firmware | Bleibt auf den Boards. Änderungen separat nach [Hardwareleitfaden](../HARDWARE.md) flashen. |

Das Image enthält den für das Basis-Bringup benötigten Paketumfang.
Die Präsenz einer Launch-Datei für optionale Funktionen bedeutet keine
vollständige Installation ihrer Treiber oder Python-Abhängigkeiten.
Ein vorhandener nativer Start mit `--face` bietet daher einen anderen Funktionsumfang.

## 1. Pi einmalig vorbereiten

1. Auf dem Pi 4 ein 64-Bit-Debian/Ubuntu mit systemd, Python 3.9 oder neuer,
   SSH und lokalem Docker Engine verwenden. Die Befehle laufen als derselbe
   SSH-Benutzer mit Zugriff auf `/var/run/docker.sock`. Docker-Zugriff ist
   administrativer Zugriff. Rootless Docker und 32-Bit-Userland sind hier
   nicht vorgesehen. Für `check` und `deploy` muss `docker compose version`
   auf dem Pi funktionieren.
2. [Pico und Verkabelung prüfen](../HARDWARE.md#raspberry-pi). Der feste
   by-id-Pfad muss mit `preflight.py` übereinstimmen. Der Container erhält
   nur dieses Gerät mit seiner numerischen Gruppe. Bei einem Boardwechsel
   die Pfade in ROS, `activate.py` und `health.py` zusammen abgleichen.
3. [Cyclone DDS und Tailscale](../src/gubot_utils/README.md) für den Pi einrichten.
   `/var/tmp/cyclonedds.xml` muss lesbar sein. Bei der
   [Projektvorlage](../src/gubot_utils/cycloneDDS/raspi_cyclonedds.xml)
   die Peer-Adressen und `tailscale0` vor Ort prüfen. Der Container verwendet
   das Hostnetzwerk. Nur in einem vertrauenswürdigen Roboternetz starten.
4. Vor der Migration den Roboter sichern, Antriebs- und Blasterversorgung
   trennen, laufende Fernsteuerung und alle nativen ROS-Starts beenden.
   Vorhandenen Dienststatus dokumentieren. Nur wenn der alte Dienst installiert
   ist und durch das Docker-Profil ersetzt werden soll, auf dem Pi
   `sudo systemctl disable --now gubot.service` ausführen. `ship.py`
   verändert keine Systemdienste.
5. Mit `df -h "$HOME" /var/lib/docker` Platz für das vollständige Archiv,
   das entpackte Image und den vorherigen Stand prüfen. Auf dem Pi ist kein
   Git-Checkout nötig. Die lokale Vorprüfung [check-pi.sh](check-pi.sh) ist
   optional. Maßgeblich ist `ship.py check`.

## 2. Windows-Rechner vorbereiten

Im Projektordner PowerShell mit Python 3.9 oder neuer und OpenSSH öffnen.
Für GitHub-Builds die [GitHub CLI](https://cli.github.com/manual/gh_run_download)
mit Leserechten für Actions verwenden. Nur für lokale Builds sind zusätzlich
Git und Docker Desktop mit ARM64-fähigem Linux-Builder erforderlich.

```powershell
Set-Location 'C:\GIT\ros\gubot'
$pi = Read-Host 'SSH-Alias oder Benutzer@Hostname des Pi 4'
ssh $pi hostname
python docker/gubot.py pi check $pi
```

Beim ersten SSH-Kontakt den Hostschlüssel über einen vertrauenswürdigen
Weg abgleichen. Für das Skript werden ein bekannter Hostschlüssel und
Login **ohne Passwortdialog** vorausgesetzt. SSH-Schlüssel im Agent
oder eine passende SSH-Konfiguration verwenden. Der Check öffnet keinen
seriellen Port. Er prüft Modell, 64-Bit-System, Docker-Server, Pico-Pfad,
DDS-Datei und den alten Dienst.

## 3. GitHub Actions und Auslieferung

Nach Aufnahme des [Workflows](../.github/workflows/pi4.yml) ins Repository
starten Änderungen an den aufgeführten ROS-Paketen, am Workflow oder an
`docker/pi4/` beim Push auf `humble_v2` oder `main` automatisch einen Build.
Der [Linux-Runner `ubuntu-24.04-arm`](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
baut nativ. Im Image läuft weiterhin ROS 2 Humble auf Ubuntu 22.04.
Der Workflow testet auch den Containerwechsel mit drei isolierten Containern.
`image.tar` und `release.json` werden für drei Tage als gemeinsames
Actions-Artefakt gespeichert. In diesem öffentlichen Repository sind die
Artefakte für angemeldete Leser zugänglich. Keine Geheimnisse, lokalen
Gesichtsprofile oder privaten Konfigurationen in die Buildquellen aufnehmen.

GitHub benötigt keinen SSH-Schlüssel für den Pi. Ein Push löst nur den
Build aus. Ein [manueller Start](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch)
ist möglich, sobald der Workflow auch auf dem Standardbranch `main` liegt.

Erfolgreiche Läufe anzeigen und die **Run-ID** des gewünschten Commits
auswählen. Die Spalte `databaseId` enthält die benötigte Nummer.

```powershell
gh auth status
gh run list -R goldjunge91/dev_bot --branch humble_v2 --status success --json databaseId,headSha,workflowName,createdAt --limit 10
```

**`--secured` bestätigt den gesicherten Roboter mit getrennter Aktorversorgung.**
Diese Bedingung muss vor Ort geprüft werden. Der Start öffnet die serielle Verbindung.

```powershell
$runId = Read-Host 'Run-ID des geprüften Gubot Pi 4 ARM64 Builds'
python docker/gubot.py pi deploy $pi --run-id $runId --secured
```

Das Skript akzeptiert ausschließlich erfolgreiche Push- und manuell
gestartete Läufe des Pi-Workflows aus `goldjunge91/dev_bot` auf den beiden
genannten Branches. Es vergleicht Commit, Tag, Prüfsumme und Konfigurations-ID.
Der Download setzt eine vertrauenswürdige GitHub-Revision voraus.
Lokale, noch nicht gepushte Änderungen fehlen im CI-Image. Für den
Run-ID-Weg muss Docker auf dem Windows-Rechner nicht laufen.

### Alternative für lokale Änderungen

Den Builder mit `docker buildx ls` prüfen. `desktop-linux` ist der Name
auf dem Entwicklungsrechner. Unter Linux kann `--builder desktop-linux`
bei geeignetem Standard-Builder entfallen.

Nur lokal bauen und testen, auch ohne Pi

```powershell
python docker/gubot.py pi build --builder desktop-linux
```

Mit lokalem Build und Auslieferung in einem Schritt

```powershell
python docker/gubot.py pi deploy $pi --builder desktop-linux --secured
```

Der Build nutzt den aktuellen Arbeitsbaum einschließlich lokaler Änderungen
innerhalb der [erlaubten Quellen](pi4/Dockerfile.dockerignore). Für Releases
saubere Git-Stände verwenden. Das Basisimage ist per Digest festgelegt,
APT-Abhängigkeiten werden beim Neubau aus den Paketquellen aufgelöst.
Bei jedem Deploy wird ein vollständiges Image-Archiv übertragen. Docker
verwendet unveränderte Build-Layer erneut.

### Wie der Wechsel funktioniert

1. Buildx erstellt das Image mit eindeutiger Versionsmarke. Der isolierte
   Test läuft ohne Netzwerk und ohne Geräte. Er prüft Launch-Argumente,
   Xacro, Pico-Konfiguration, Pluginregistrierung und das Laden der Bibliotheken.
2. SCP überträgt das Archiv. Vor dem Laden verifiziert der Pi SHA-256,
   danach Image-ID, Betriebssystem, Architektur, Startprogramm und Benutzer.
   Meldet Docker beim Import eine abweichende OCI-Manifest-ID, prüft das
   Skript den Tag im Archivindex, den SHA-256-Wert des Manifests und dessen
   Verweis auf die erwartete Image-Konfiguration.
   Auf dem Pi läuft derselbe Test ohne Geräte. Fehler bis hier lassen
   den laufenden Container unverändert.
3. Der Pi speichert pro Release die DDS- und Compose-Datei. Compose erstellt
   den Container ohne Download und ohne Start. Nach Prüfung der Image-ID stoppt
   der Wechsel den bisherigen verwalteten Container. Es läuft immer nur
   ein verwalteter Treiber. Der neue Prozess hat keine zusätzlichen
   Linux-Capabilities und keine automatische Neustartregel.
4. Zwei aufeinanderfolgende Prüfungen müssen erfolgreich sein. Sie verlangen
   einen lokal geöffneten Pico im Controllerprozess, drei aktive Controller,
   frische `/joint_states` für alle vier Räder und eine fehlerfreie Meldung
   `Pico Serial Connection` auf `/diagnostics`. Die gemeldete Leserate muss im Normalbereich liegen und der IMU-Fehlerzähler über zwei Diagnosen stabil bleiben. Das Startfenster beträgt
   100 Sekunden zuzüglich einer bereits laufenden Prüfung. Diese Werte
   sind Starttoleranzen für den Pi 4 und keine gemessenen Echtzeitgrenzen.
5. Erst danach gilt der Stand als übernommen. Ein Fehler während des
   Wechsels stoppt den Kandidaten und prüft den zuvor laufenden Container
   erneut. Beim ersten Deployment oder bei zuvor bewusst gestopptem
   Betrieb bleibt der Antrieb aus. Auch ein erfolgreicher automatischer
   Rückweg lässt den fehlgeschlagenen Deploy mit Fehlercode enden.

Nach der Übernahme die ROS-Verbindung vom Companion-PC, die Fahrsperre
und die [Hardwareprüfungen](../HARDWARE.md) separat bestätigen.
Der Starttest misst weder Bremsweg noch physische Sicherheit. Das Skript
sendet keinen Fahrbefehl und setzt die Fahrsperre nicht zurück.

## 4. Status, Rückkehr und Neustart

Die folgenden Befehle sind **einzelne Aktionen**. Die Anzeige nennt
Containernamen und Image-ID. Bei laufendem Container prüft `status` zusätzlich
den ROS-Zustand und meldet Kommunikationsfehler mit einem Fehlercode. `rollback` tauscht den aktuellen und den
vorherigen akzeptierten Stand einschließlich DDS-Datei. Der vorherige
Container muss noch vorhanden sein.

```powershell
python docker/gubot.py pi status $pi
python docker/gubot.py pi rollback $pi --secured
```

```powershell
python docker/gubot.py pi stop $pi
python docker/gubot.py pi start $pi --secured
```

Nach einem Pi-Neustart ist ein bewusster `start` erforderlich. Es gibt
keinen automatischen Neustart nach einem späteren Betriebsausfall.
Der automatische Rückweg gilt für den Wechsel und seine Startprüfung.

Bei SSH-Abbruch zuerst `status` ausführen. Eine aktive Transaktion hält
die Sperre. Bleibt nach einem Abbruch `pending` stehen, das Gerät sichern,
die Ursache klären und `python docker/gubot.py pi recover $pi --secured`
aufrufen. Wenn auch die Wiederherstellung scheitert, hält das Skript
den fehlgeschlagenen Stand an und bewahrt das Journal zur Diagnose.
Bei fehlendem Pico oder defektem Docker zuerst die Voraussetzung
wiederherstellen. `stop` beendet einen ausstehenden Wechsel ohne Neustart.

**Ausfall der USB-Verbindung.** Bei einem virtuellen USB-Abzug auf dem
Humble-Testrechner hat die Prüfung den Ausfall erkannt. LibSerial 1.0.0-7
warf beim Beenden einen E/A-Fehler und der Controllerprozess brach ab.
Die Containerkonfiguration begrenzt Core-Dumps. Bei verlorener Verbindung
Aktorversorgung trennen, `stop` ausführen und die Verkabelung prüfen.
Erst nach Prüfung des by-id-Pfads kontrolliert neu starten. Ein laufender
Container allein belegt keine funktionierende Verbindung.

Auf dem Pi zeigt `docker logs --tail 100 CONTAINERNAME` die Startausgabe.
Der Releasezustand liegt unter `~/.local/state/gubot-pi4/`. Abgeschaltete
ältere Container und Images bleiben für die Diagnose erhalten. Speicher
überwachen und nur gezielt veraltete Stände außerhalb von `current`,
`previous` und `pending` entfernen. Kein pauschales Docker-Pruning ausführen.

## Tests für die Entwicklung

Im Projektverzeichnis mit Python 3

```bash
python3 docker/gubot.py pi test
```

Der Runner ruft zusätzlich `python3 -B docker/pi4/test_docker.py IMAGE_TAG`
mit dem soeben gebauten Image auf. Unter Linux prüft er zunächst einen
ungestarteten Compose-Container mit `/dev/null` als Ersatzgerät.
Die drei laufenden Testcontainer erhalten weder
Geräte noch Netzwerkzugriff. Der Test ersetzt die ROS-Prüfung in diesen
Containern durch ein Testskript und kontrolliert die Versionswechsel.
Er entfernt danach nur seine eigenen Testcontainer.

Optional auf einem isolierten ROS-2-Humble-Testrechner mit gebautem
Workspace und ohne reale Geräte einen virtuellen Pico verwenden.
Der Test startet das Hardware-Bringup mit einem Pseudoterminal und
beendet die eigenen Prozesse nach der Prüfung. `--disconnect` simuliert
zusätzlich einen abgezogenen Pico mit dem oben beschriebenen LibSerial-Fehler.

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
unset CYCLONEDDS_URI ROS_DISCOVERY_SERVER
ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=194 RMW_IMPLEMENTATION=rmw_cyclonedds_cpp python3 docker/pi4/test_pty.py
```
