# Gubot Dashboard

Die Windows-Simulation startet das Dashboard mit dem Fahrknoten manual_drive.
Für Tastaturbefehle muss das Fenster aktiv sein. W/S fährt, Q/E verschiebt
seitlich und A/D dreht. Beim Fokusverlust wird die Fahrt gesperrt. Tasten
loslassen, Sticks zentrieren und RE-ENABLE MOTION anklicken.

Die Anzeige nutzt /imu/data und /odometry/filtered. Bei fehlender simulierter
Batterie bleibt N/A sichtbar. Der Fahrknoten nutzt /gubot_sim/manual über twist_mux.
Bei aktiver Dashboard-Steuerung ist dieser Eingang reserviert, auch im Stillstand.
Für externe Nav2-Ziele (z. B. aus RViz) oder gubot_joy mit dashboard:=false starten.
Das aktive Dashboard leitet nur während eigener angenommener Ziele aktuelle
Nav2-Befehle an den Fahrknoten weiter.
**STOP MOTION** sperrt in Gazebo den Fahrcontroller für alle Fahrquellen.
**RE-ENABLE MOTION** hebt die Dashboard-Sperre auf. Erst nach einer
Neutralstellung akzeptiert der Controller neue Fahrbefehle. Eine unabhängig
gesetzte Bedienersperre bleibt bestehen. Das Dashboard ersetzt keinen
Hardware-Not-Aus.

## Betriebsarten

| Auswahl | Bedienung |
|---|---|
| Manuell | Tastatur oder Xbox und optional die Blasteranimation verwenden. |
| Gesichtserkennung | Kamerabild mit Gesichtsrahmen anzeigen. Der Roboter bleibt stehen. |
| Karte & Ziele | Freie Flächen anklicken. **Ziel anfahren** startet das letzte Ziel. **Stopp** bricht ab. |
| Patrouille | Mindestens zwei Wegpunkte wählen. Nach dem ersten ausgewerteten Bild **Start** anklicken. Die Erkennung läuft während der Fahrt und in der Pause. |

Mit dem Windows-Starter ist SLAM aktiv. **Speichern** erzeugt für jede Karte
einen eigenen Zeitstempel im WSL-Verzeichnis `~/GubotMaps`. Im Modus
`navigation:=map` lädt AMCL standardmäßig die Karte `obstacles`. Über **Laden**
lassen sich Karten aus demselben Koordinatensystem und derselben Welt wählen.
Die Lokalisierung geht von der Standard-Startpose aus. Vor der ersten Fahrt
die grüne Positionsmarkierung prüfen. Beim Wechsel der Karte neue Punkte setzen.

**Pause** bewahrt den aktuellen Wegpunkt.
**Fortsetzen** fährt ab dieser Stelle weiter. **Stopp**, Moduswechsel,
Fokusverlust und **K** beenden die Route. Nach einer Sperre zuerst
**RE-ENABLE MOTION** drücken. Die Patrouille muss danach neu gestartet werden.

Außerhalb des manuellen Modus ist die Blasteranimation gesperrt.
Die Patrouille prüft den Fahrweg mit LiDAR und braucht aktuelle Radodometrie.
Details stehen in der
[Anleitung zur Simulation](../../docs/gesichtserkennung-und-patrouille.md).

## Nerf Blaster in Gazebo

1. Das Dashboard fokussieren und gegebenenfalls **RE-ENABLE MOTION** drücken.
2. **Enable blaster** gibt nur die Animation frei. Die Hardwarefreigabe bleibt aus.
3. **Tilt** zeigt die gemessene Neigung links und den Sollwert rechts an.
   Der Schieber deckt etwa ±29,8° ab. **Center** stellt den Sollwert auf 0°.
4. **Wheel test** bewegt die beiden Schwungräder für zwei Simulationssekunden.
   **Simulate shot** animiert einmal Schwungräder und Schieber, ohne Dartflug.
5. **Stop & lock** stoppt die Animation und sperrt nur den Blaster.
   **STOP MOTION**, Fokusverlust oder ausbleibende Bedienmeldungen sperren
   auch die Blaster-Bedienung. Die Freigabe muss danach erneut erfolgen.

Bei fehlendem Modell, stehender Simulationsuhr oder fehlenden Gelenkdaten bleibt
das Bedienfeld gesperrt. Die Fahrsteuerung bleibt unabhängig vom Blaster.

### Tastatur im aktiven Dashboard

| Taste | Gazebo-Funktion |
|---|---|
| 2 / 1 | Animation freigeben / stoppen und sperren |
| T / G | Neigung um etwa 2,9° erhöhen / verringern |
| C | Neigung auf 0° setzen |
| R / F | Animationsgeschwindigkeit der Schwungräder um 5 Prozentpunkte ändern |
| V | Schwungräder zwei Simulationssekunden testen |
| Leertaste | Tastaturfahrt stoppen und eine Schussbewegung simulieren |
| K | Fahrt und Blaster sperren |

Die Belegung orientiert sich an `gubot_utils/scripts/teleop_twist_nerf_keyboard.py`.
Das Terminalprogramm wird nicht benötigt. E und D bleiben Fahrtasten.
Die Leertaste löst bei gehaltenem Tastendruck keine Wiederholungen aus.

### Xbox-Controller in Gazebo

Im Dashboard **Xbox controller** auswählen, beide Sticks zentrieren und
Schultertasten, RT und Steuerkreuz loslassen. Die Belegung folgt
`gubot_joy/scripts/teleop__nerf_joystick.py`. Das Dashboard liest den
Controller selbst. Der Hardware-Knoten bleibt aus.

| Eingabe | Gazebo-Funktion |
|---|---|
| LB + RB zusammen 3 Sekunden halten | Blaster freigeben oder sperren, einmal pro Halten |
| LB / RB einzeln antippen | Beim Loslassen um 0,05 rad (ca. 2,9°) nach unten / oben neigen |
| RT über 75 % drücken | Eine Schussbewegung simulieren. Vor der nächsten auf höchstens 25 % zurückgehen |
| Steuerkreuz in beliebiger Richtung | Animation sofort stoppen und Blaster sperren. Die Sticks bleiben aktiv |

Beim Wechsel der Eingabequelle oder bei Verbindungsverlust sperrt sich der
Blaster. Nach dem Wiederverbinden erst loslassen und erneut freigeben.
Bei optionalem `require_lb:=true` bleibt LB allein für die Fahrt reserviert.
In diesem Fall lässt sich die Neigung auch am Schieberegler verringern.

## Integrationstests ohne Hardware

Eine eigene, unbenutzte ROS-Domäne und Gazebo-Partition verwenden. In
beiden Terminals ROS 2 Humble und das gebaute Workspace-Overlay laden.
Das Beispiel verwendet die mitgelieferte Hinderniswelt. Den Test jeweils
mit einer frischen Simulation an der Standardposition beginnen.

```bash
export ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=187
export IGN_PARTITION=gubot_nav_test GZ_PARTITION=gubot_nav_test
export QT_QPA_PLATFORM=offscreen OPENBLAS_NUM_THREADS=1
```

Im ersten Terminal die Simulation starten. Bei `headless:=true` lädt
`dashboard:=true` den reservierten Mux-Eingang. Die Testdatei erzeugt
das Qt-Fenster und den Fahrknoten selbst.

```bash
ros2 launch gubot_gazebo simulation.launch.py headless:=true rviz:=false \
  dashboard:=true navigation:=slam use_camera:=true
```

Im zweiten Terminal nach der Nav2-Aktivierung vom Projektordner aus testen.

```bash
GUBOT_NAV_E2E=slam python3 -m pytest -qs src/robot_dashboard/test/test_navigation_sim.py
GUBOT_PANEL_E2E=1 python3 -m pytest -qs src/robot_dashboard/test/test_blaster_panel_sim.py
```

Für den zweiten Durchlauf den Simulator beenden und mit `navigation:=map`
neu starten. Der Planungstest fragt nur einen Pfad durch die Fassreihe ab.

```bash
GUBOT_NAV_E2E=map python3 -m pytest -qs src/robot_dashboard/test/test_navigation_sim.py
GUBOT_PLAN_E2E=1 python3 -m pytest -qs src/robot_dashboard/test/test_obstacle_plan_sim.py
```

Der SLAM-Test legt eine Karte im WSL-Benutzerkonto ab. Der Abstandstest
ersetzt vorübergehend nur die lokale Messung im Testprozess. Die Prüfung
der Gesichtserkennung nutzt, falls vorhanden, das lokale Matplotlib-Beispielbild.
Eine erkannte Person hat keinen Einfluss auf Fahrziel oder Blaster.
