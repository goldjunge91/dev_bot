# NERF OS PRO - Modular PlatformIO Edition

Die C++-Firmware für den optionalen Blaster verwendet eine Zustandsmaschine (FSM). Die Stromversorgung der Aktoren muss für den Flash-Test getrennt bleiben.

Das Projekt wurde für **PlatformIO** (VS Code / CLion) optimiert und trennt Konfiguration, Logik und Kommunikation sauber voneinander.

## Aufbau und Installation

[Pro Micro prüfen und flashen](../../../../HARDWARE.md#pro-micro).
Das einzige Firmwareprofil in [platformio.ini](platformio.ini) heißt
`leonardo`. Die `native`-Profile sind Hosttests. Platine, Takt, Spannung
und Bootloader vor dem Upload prüfen.

- [src/main.cpp](src/main.cpp) initialisiert USB, UART und die Hauptschleife.
- [include/Config.h](include/Config.h) enthält Pins, Zeiten und Vorgaben
  wie `SHOT_DURATION_DEFAULT` und `TILT_NEUTRAL_DEFAULT`.
- [lib/Comms](lib/Comms/) verarbeitet serielle Befehle.
- [lib/FSM](lib/FSM/) enthält die Zustandsmaschine.
- [lib/Control](lib/Control/) enthält die Hardwaresteuerung.

## 📡 Serial Command Interface

Der Blaster kann über USB (Serial) oder UART (Serial1) gesteuert werden.
**Baudrate:** 115200

### 1. System & Sicherheit

Grundlegende Befehle für den Status und die Sicherheit des Blasters.

| Befehl | Beschreibung |
| --- | --- |
| `ARM` | **Scharfschalten.** Aktiviert die ESC-Signalausgabe. |
| `DISARM` | Fordert das Entschärfen in der Firmware an. |
| `STOP` | Alias für DISARM. Die Versorgung bleibt eingeschaltet. |
| `STATUS` | Zeigt den Systemstatus (ARMED / DISARMED) an. |
| `HELP` | Listet alle verfügbaren Befehle auf. |
| `SAVE` | Gibt die aktuelle Konfiguration (Nullpunkte, Timings) auf der Konsole aus. |

### 2. Firing (Schusssteuerung)

Diese Befehle können Mechanik bewegen. Für den Flash-Test ausschließlich `STATUS` verwenden.

| Befehl | Beschreibung |
| --- | --- |
| `SHOT <val>` | Startet einen kompletten Schusszyklus. `<val>` = Leistung in % (0-100). |
| `TEST_ESC <val>` | Zeitbegrenzter ESC-Test gemäß `ESC_TEST_LIMIT_MS`. |
| `TEST_SHOT <ms>` | Betätigt **nur** den Pusher (ohne Flywheels). Ideal zum Testen der Mechanik. |

### 3. Tilt (Neigung)

Steuerung der Höhenverstellung.

| Befehl | Beschreibung |
| --- | --- |
| `UP <ms>` | Fährt den Blaster für `ms` Millisekunden nach oben. |
| `DN <ms>` | Fährt den Blaster für `ms` Millisekunden nach unten. |
| `T_POS <us>` | Gibt einen Pulswert vor. Der Winkel wird nicht gemessen. |
| `TU` / `TD` | "Tilt Up/Down Nudge": Kleine Schritte zur Feinjustierung. |

### 4. Wartung & Setup (Kalibrierung)

**Vorsicht:** Diese Befehle verändern grundlegende Parameter oder starten spezielle Kalibrierungsmodi.

| Befehl | Beschreibung |
| --- | --- |
| `CAL` | **ESC-Kalibrierung.** Startet den Prozess zum Einlernen der ESC-Gaswege (Max -> Min). Kein Schritt der Flash-Prüfung. |
| `PWM <us>` | Sendet ein rohes PWM-Signal (Mikrosekunden) an die ESCs (Manuelle Kontrolle). |
| `NF` / `NB` | "Nudge Fwd/Back": Bewegt den Pusher schrittweise vor/zurück (bei Klemmern). |
| `ZERO_S <us>` | Setzt den Nullpunkt (Ruheposition) des **Shot-Servos** (Pusher). |
| `ZERO_T <us>` | Setzt den Nullpunkt (Mittelstellung) des **Tilt-Servos**. |
| `SET_SHOT <ms>` | Definiert die Dauer des Schusszyklus (Pusher-Laufzeit). |

## 🛠 Entwicklungshinweise

1. **Header-Dateien:** Wenn du neue Module erstellst, achte darauf, `.h` (Deklaration) und `.cpp` (Implementierung) zu trennen.
2. **State Machine:** Änderungen an der Schusslogik sollten in `FiringFSM.cpp` erfolgen.
3. **Includes:** Da `Config.h` im `include`-Ordner liegt, kann sie überall mit `#include "Config.h"` eingebunden werden.
