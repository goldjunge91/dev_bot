# Gesichtserkennung und Patrouille im Gazebo-Dashboard

[Gubot-Simulation.cmd](../Gubot-Simulation.cmd) startet den Simulator mit
Kamera, RViz und Dashboard. Die manuelle Steuerung ist vorausgewählt.
Ein zweiter Fahr- oder Kameraknoten ist für diese Modi nicht erforderlich.

## Bedienung

| Modus | Was beim Wechsel geschieht |
|---|---|
| Manuell | Die Patrouille endet. Nach dem Loslassen der Tasten oder Zentrieren der Sticks ist die manuelle Fahrt möglich. |
| Gesichtserkennung | Die Fahrt stoppt. Das Dashboard markiert erkannte Gesichter im Kamerabild. |
| Karte & Ziele | Die Fahrt stoppt. Auf der Karte mindestens zwei freie Punkte anklicken. |
| Patrouille | Die Kamera läuft. **Start** braucht Wegpunkte, Lokalisierung und ein aktuelles Bild. |

**Pause** hält die Patrouille an. **Fortsetzen** plant erneut zum selben
Wegpunkt. **Stopp** setzt die Route auf den ersten Wegpunkt
zurück. Auch bei einer Pause oder nach dem Anhalten bleibt die Erkennung
im Patrouillenmodus aktiv.

Bei **K**, **STOP MOTION** oder Fokusverlust wird die Fahrt gesperrt.
Danach sind **RE-ENABLE MOTION** und ein neuer Start erforderlich.
Bei ausgebliebenen Dashboard-Meldungen, einer unterbrochenen Simulationsuhr
oder veralteten Kamerabildern pausiert die Patrouille. Vor dem Fortsetzen
den angezeigten Grund prüfen.

Der Windows-Starter verwendet SLAM und Nav2. Die Patrouille fährt die
markierten Punkte in der gewählten Reihenfolge wiederholt an. Während
der Fahrt aktualisiert Nav2 den globalen Pfad und berücksichtigt
LiDAR-Hindernisse in der lokalen Kostenkarte. Ziele müssen in bekannten
freien Zellen liegen. Der globale Planer darf durch unbekannten Raum planen.
Der Fahrknoten verlangt aktuelle Scans, Radodometrie und die Transformation
von `map` nach `base_link`. Bei einem Treffer innerhalb von 38 cm um
`base_link` hält er an. Fehlgeschlagene Ziele oder ein Zeitlimit von
120 Sekunden pro Wegpunkt erfordern eine bewusste Fortsetzung.
Bei fehlender Navigation gibt es keinen automatischen Wechsel zur Quadratfahrt.

Nur mit explizitem `navigation:=off` oder beim direkten ROS-Start ohne
Navigationsargument gilt die bisherige Quadratfahrt mit vier Seiten von
je 60 cm, lokaler LiDAR-Prüfung und Radodometrie. Sie verwendet keine Karte.

Der Kameraeingang prüft den Aufnahmezeitstempel gegen die Simulationsuhr.
Wiederholte Bilder und Bilder mit mehr als 600 ms Alter erneuern die
Freigabe nicht. Das entspricht drei Perioden der 5-Hz-Kamera. Für die
getrennte Clock-Bridge sind höchstens 150 ms Vorlauf zugelassen. Nach
einem Rücksprung der Uhr verwirft die Patrouille die bisherige Route und
benötigt neue Messungen sowie die bewusste Fortsetzung durch den Bediener.
Die Abstände und Zeitgrenzen sind Simulationsparameter. Ein Bremsweg am
echten Fahrzeug wurde damit nicht gemessen.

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

Dieser Test kontrolliert zusätzlich, ob der Controller trotz laufender
Fahrbefehle stoppt, ob beide Sperren unabhängig bleiben und ob nach dem
Rücksetzen zunächst eine Neutralstellung erforderlich ist. Als Stillstand
gilt im Test eine gemessene Vorwärtsgeschwindigkeit unter 0,01 m/s. Die
Kontrollfahrt vor und nach der Sperre muss mehr als 0,05 m/s erreichen.

Für den getrennten Test der beiden Hardware-Manager muss die lokale
ROS-Domäne 189 frei sein. Der Test ersetzt vor dem Start beide Plugins
durch `mock_components/GenericSystem` und kontrolliert den XML-Inhalt.
Er beendet den optionalen Manager und prüft anschließend den Aktivzustand
des Antriebs. Er öffnet keine seriellen Geräte.

```bash
ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=189 GUBOT_MOCK_MANAGERS=1 \
  python3 -m pytest -q src/gubot_controller/test/test_manager_isolation.py
```
