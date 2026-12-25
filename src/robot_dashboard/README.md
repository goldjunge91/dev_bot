# Gubot Dashboard

Die Windows-Simulation startet das Dashboard mit dem Fahrknoten manual_drive.
Für Tastaturbefehle muss das Fenster aktiv sein. W/S fährt, Q/E verschiebt
seitlich und A/D dreht. Beim Fokusverlust wird die Fahrt gesperrt. Tasten
loslassen, Sticks zentrieren und RE-ENABLE MOTION anklicken.

Die Anzeige nutzt /imu/data und /odometry/filtered. Bei fehlender simulierter
Batterie bleibt N/A sichtbar. Der Fahrknoten nutzt /gubot_sim/manual über twist_mux.
Bei aktiver Dashboard-Steuerung ist dieser Eingang reserviert, auch im Stillstand.
Für Navigation oder gubot_joy das Dashboard mit dashboard:=false abschalten.
Die Sperre betrifft die manuelle Simulation und ersetzt keinen Hardware-Not-Aus.

## Betriebsarten

| Auswahl | Bedienung |
|---|---|
| Manuell | Tastatur oder Xbox und optional die Blasteranimation verwenden. |
| Gesichtserkennung | Kamerabild mit Gesichtsrahmen anzeigen. Der Roboter bleibt stehen. |
| Patrouille | Nach dem ersten ausgewerteten Bild **Start** anklicken. Die Erkennung läuft während der Fahrt und in der Pause. |

**Pause** bewahrt den aktuellen Wegpunkt und die Fahrphase.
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
