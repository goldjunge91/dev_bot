# gubot_patrol

Einfacher Patrouillen-Node: fährt ein Quadrat (konfigurierbare Beinlänge
und Geschwindigkeit) und publiziert auf `cmd_vel_nav` (twist_mux-Eingang,
Priorität 10). Über den Service `/patrol_node/set_enabled` (`SetBool`)
lässt sich die Patrouille an-/abschalten; der Status wird auf
`/patrol_node/active` (`Bool`) publiziert.

Der Knoten startet deaktiviert. Er benötigt frische Daten von `scan` und
`odometry/wheels`. Die Seitenlänge ergibt sich aus Geschwindigkeit mal
`leg_duration_secs`. Die Odometrie bestimmt die tatsächlichen Phasenwechsel.
Bei Hindernissen, Zeitüberschreitung oder fehlenden Sensordaten stoppt der
Knoten und muss erneut aktiviert werden.

## Aufbau

| Datei | Inhalt |
|---|---|
| `gubot_patrol/patrol_logic.py` | Pure Zustandsmaschine (kein rclpy): `PatrolParams`, `PatrolPhase`, `advance_phase`, `command_for_phase` |
| `gubot_patrol/route.py` | Sensorprüfung, Wegpunkte, Kurskorrektur und Halt bei Hindernissen |
| `gubot_patrol/patrol_node.py` | ROS-Knoten mit Timer, Publisher und Service |
| `config/patrol_params.yaml` | Default-Parameter |

## Tests

```bash
colcon test --packages-select gubot_patrol
```

| Datei | Ebene | Inhalt |
|---|---|---|
| `test/test_patrol_logic.py` | Pure Unit-Tests | Phasenwechsel, Modulo-Wrap, Kommandos, voller Quadrat-Zyklus |
| `test/test_route_feedback.py` | Sensoren | Veraltete, unvollständige und ungültige Daten |
| `test/test_patrol_node_rclpy.py` | rclpy-Integration | Timer, Status, Phasenwechsel und Aktivierungsservice |

Die rclpy-Tests sind deterministisch: der Node-Timer wird gecancelt und
`_on_timer` direkt aufgerufen — kein `sleep`-basiertes Warten.
