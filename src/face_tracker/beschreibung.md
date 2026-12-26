# Übersicht der Launch-Dateien und Skripte (Face Tracking)

Dieses Dokument beschreibt die Struktur und die einzelnen Komponenten für das Face Tracking.

## 1. [face_tracker.launch.py](launch/face_tracker.launch.py)

**Das Herzstück (Software-Logik)**

* **Zweck:** Startet alle Analyse-Nodes für das Face Tracking.
* **Komponenten:**
  * `detect_face`: Gesichtserkennung im Kamerabild.
  * `follow_face`: Berechnet Fahrbefehle basierend auf der Gesichtsposition.
* **Besonderheit:** Enthält **keinen Kamera-Treiber**. Erwartet Bilder auf dem Topic `/camera/image_raw`.
* **Wann nutzen:** Im [Basisstart](../gubot_bringup/README.md) ist `launch_face_tracker` standardmäßig aus. Der Sentry-Launch aktiviert den Tracker standardmäßig.

---

## 2. [face_tracker_sim.launch.py](launch/face_tracker_sim.launch.py)

**Simulations-Modus (Gazebo)**

* **Zweck:** Konfiguriert das Tracking für die virtuelle Welt.

---

## 3. [face_tracker_udp.launch.py](launch/face_tracker_udp.launch.py)

**Remote-Betrieb (UDP)**

* **Zweck:** Empfängt Video-Daten per Netzwerk für externes Processing.

---

## 4. [detect_face.py](face_tracker/detect_face.py)

**Gesichtserkennung**

* **Zweck:** Sucht Gesichter im Bild und vergleicht sie mit bekannten Profilen.

---

## 5. [follow_face.py](face_tracker/follow_face.py)

**Bewegungssteuerung**

* **Zweck:** Berechnet die Fahrbefehle (`/cmd_vel_tracker` im Standard-Launch), um ein Gesicht zu verfolgen.

---

## 6. [fire_at_face.py](face_tracker/fire_at_face.py)

Die Datei ist als separates Programm vorhanden. Die Tracker-Launchdateien
und [Sentry](../gubot_bringup/launch/sentry.launch.py) starten dieses Programm
nicht. Die [Dashboard-Modi](../../docs/gesichtserkennung-und-patrouille.md)
sind unabhängig davon zu prüfen.

---

## 7. [register_face.py](face_tracker/register_face.py)

**Gesichter anlernen**

* **Zweck:** Werkzeug zum Aufnehmen und Speichern neuer Gesichter.

---

## 8. [udp_cam_sender.py](face_tracker/udp_cam_sender.py) & [udp_cam_receiver.py](face_tracker/udp_cam_receiver.py)

**Video-Streaming**

* **Zweck:** Überträgt das Kamerabild live per UDP an einen anderen PC (Offloading).

---

## 9. [fake_face_publisher.py](face_tracker/fake_face_publisher.py)

**Test-Werkzeug**

* **Zweck:** Simuliert Gesichtserkennungen zum Testen der Mechanik ohne Kamera.

---

## 10. [process_image.py](face_tracker/process_image.py)

**Bildverarbeitung**

* **Zweck:** Gemeinsame Bibliothek für Gesichtserkennungs-Algorithmen.
