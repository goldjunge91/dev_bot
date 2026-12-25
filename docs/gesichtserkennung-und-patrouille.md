# Gesichtserkennung und Patrouille im Gazebo-Dashboard

[Gubot-Simulation.cmd](../Gubot-Simulation.cmd) startet den Simulator mit
Kamera, RViz und Dashboard. Die manuelle Steuerung ist vorausgewählt.
Ein zweiter Fahr- oder Kameraknoten ist für die drei Modi nicht erforderlich.

## Bedienung

| Modus | Was beim Wechsel geschieht |
|---|---|
| Manuell | Die Patrouille endet. Nach dem Loslassen der Tasten oder Zentrieren der Sticks ist die manuelle Fahrt möglich. |
| Gesichtserkennung | Die Fahrt stoppt. Das Dashboard markiert erkannte Gesichter im Kamerabild. |
| Patrouille | Die Kamera läuft. **Start** wird nach dem ersten ausgewerteten Bild verfügbar. |

**Pause** hält die Patrouille an. **Fortsetzen** setzt die unterbrochene
Gerade oder Drehung fort. **Stopp** setzt die Route auf die erste Seite
zurück. Auch bei einer Pause oder nach dem Anhalten bleibt die Erkennung
im Patrouillenmodus aktiv.

Bei **K**, **STOP MOTION** oder Fokusverlust wird die Fahrt gesperrt.
Danach sind **RE-ENABLE MOTION** und ein neuer Start erforderlich.
Bei ausgebliebenen Dashboard-Meldungen, einer unterbrochenen Simulationsuhr
oder veralteten Kamerabildern pausiert die Patrouille. Vor dem Fortsetzen
den angezeigten Grund prüfen.

Die Route wiederholt vier Seiten von je 60 cm mit 90°-Drehungen. Die
Radodometrie bestimmt, wann Gubot die nächste Ecke erreicht. Sie korrigiert
seitliche Abweichungen und den Kurs. Schlupf kann die geschätzte Position
mit der Zeit verschieben. Bei ausbleibendem Fortschritt nach 14 Sekunden
pro Phase mit **Stopp** die Route zurücksetzen und die Ursache prüfen.

Für die Fahrt müssen `/scan` und `/odometry/wheels` aktuelle Daten liefern.
Bei fehlender Rückmeldung, Hindernissen innerhalb von 38 cm um den
Laserscanner oder einem mittig blockierten Fahrweg hält Gubot an. Nur in
Gazebo versucht er bei einem seitlich versetzten Hindernis einen begrenzten
Seitenschritt, wenn die Gegenseite frei ist. Ein blockierter Ausweichweg
führt zum Halt. Vor dem Fortsetzen den Weg prüfen. Diese lokale Prüfung
hat keine Karte und erkennt nur Hindernisse in der Scanebene.

## Kamera und Profile

Die [Vorschau](../src/robot_dashboard/robot_dashboard/vision.py) verarbeitet
in einem eigenen Prozess bis zu vier Bilder pro Sekunde von `/camera/image_raw`.
Die Gazebo-Kamera liefert fünf Bilder pro Simulationssekunde. Die Vorschau nutzt die
Gubot-Bibliothek `face_tracker.process_image` lokal. Es werden keine Bilder
oder Namen an Fahr- und Blasterknoten gesendet. Die Erkennung beeinflusst
die Route nicht. Die Blastersteuerung ist in beiden Kameramodi gesperrt.

Der ROS-Parameter `encodings_path` verweist standardmäßig auf
`~/.ros/face_detector/encodings.pkl` im WSL-Benutzerkonto. Nur eigene,
vertrauenswürdige Profildateien verwenden. Fehlt die Datei, läuft die
Detektion mit der Kennzeichnung „Unbekannt“. Die mitgelieferte Hinderniswelt
enthält keine Personen. „Keine Gesichter erkannt“ bei aktivem Livebild
ist dort normal. Mit `use_camera:=false` bleibt der manuelle Modus nutzbar,
die Patrouille lässt sich ohne ausgewertetes Bild nicht starten.

## Zusammenspiel der ROS-Knoten

- [manual_drive](../src/robot_dashboard/robot_dashboard/manual_drive.py)
  wählt zwischen Handsteuerung, Stillstand und der
  [Patrouillenlogik](../src/gubot_patrol/gubot_patrol/route.py).
  Nur dieser Knoten bedient den Dashboard-Eingang `/gubot_sim/manual`. Der
  eigenständige Patrouillenknoten wird dafür nicht zusätzlich gestartet.
- Der eigenständige [Patrouillenknoten](../src/gubot_patrol/gubot_patrol/patrol_node.py)
  startet deaktiviert und hält bei einem Hindernis ohne Ausweichmanöver an.
  Der externe Tracker gibt seinen Eingang ohne Gesicht bei deaktivierter
  Suche nach einem einmaligen Stopp frei.
- Der separate [Kamerastart](../src/face_tracker/launch/face_tracker_sim.launch.py)
  lädt standardmäßig nur den Detektor mit Simulationszeit. Der gemeinsame
  Startpfad lädt keinen automatischen Blasterknoten.

## Simulationstests wiederholen

Im Projektverzeichnis in WSL mit `bash scripts/sim_wsl.sh start headless:=true`
eine eigene Testinstanz starten. In einem zweiten WSL-Terminal im selben
Projektverzeichnis folgende Befehle ausführen. Die Tests erzeugen ein eigenes
Dashboard ohne sichtbares Fenster.

```bash
source ~/.local/share/gubot/windows-sim/install/setup.bash
export ROS_DOMAIN_ID=181 ROS_LOCALHOST_ONLY=1
export IGN_PARTITION=gubot_windows_181 GZ_PARTITION=gubot_windows_181
export QT_QPA_PLATFORM=offscreen OPENBLAS_NUM_THREADS=1
cd src/robot_dashboard
GUBOT_PANEL_E2E=1 GUBOT_MODES_E2E=1 GUBOT_FULL_SQUARE=1 \
  python3 -m pytest -p no:cacheprovider -q -s test
```

Der Modustest fährt eine Runde, prüft Pause und Stopp und speist ein
Hindernis direkt in den Testprozess ein. Wenn das Matplotlib-Beispielbild
`grace_hopper.jpg` installiert ist, prüft er damit zusätzlich die lokale
Gesichtsdetektion während der Fahrt. Persönliche Profile sind dafür unnötig.

Die Testinstanz anschließend im ersten Terminal beenden. Für den separaten
Vergleich zwischen Mecanum-Odometrie und Gazebo-Weltposition im zweiten
Terminal wieder ins Projektverzeichnis wechseln. Der Test startet seinen
eigenen Gazebo-Server und benötigt eine freie lokale ROS-Domäne.

```bash
cd ../..
ROS_DOMAIN_ID=184 GUBOT_E2E=1 launch_test src/gubot_gazebo/test/test_e2e_sim_drive.py
```
