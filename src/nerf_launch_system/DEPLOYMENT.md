# Blaster am Gubot in Betrieb nehmen

1. [Hardware sichern und Boardprofil abgleichen](../../HARDWARE.md#vor-dem-flashen).
   Das PlatformIO-Projekt liegt in [firmware/nerf_micro](firmware/nerf_micro/).
   Der Einstiegspunkt ist [src/main.cpp](firmware/nerf_micro/src/main.cpp).
2. Bei Firmwareänderungen [Pro Micro prüfen und flashen](../../HARDWARE.md#pro-micro).
   Bei reinen ROS-Änderungen genügt der Build des Hostsystems.
3. [Status ohne Aktoren abfragen](../../HARDWARE.md#serieller-test).
   Den Monitor danach schließen. Auf dem Pi den realen USB-Pfad prüfen.
4. [Basisstart ohne Blaster-Hardware testen](../../HARDWARE.md#raspberry-pi).
   Das Modell ist standardmäßig sichtbar. Die optionale USB-Verbindung
   und die automatische Freigabe sind standardmäßig aus.
5. Falls die optionale Hardware bereits separat in Betrieb genommen wurde,
   lässt sich ihr eigener Manager mit
   `ros2 control list_controllers -c /nerf_hw/controller_manager` prüfen.
   Bei deaktiviertem Modul ist dieser Manager nicht vorhanden.
   Nie parallel zum vollständigen Roboter den Standalone-Launch starten.

Die [ROS-Schnittstelle](README.md) meldet die Übergabe von Befehlen.
Ein positiver Service-Rückgabewert bestätigt keine mechanische Bewegung.
Bei fehlender oder veralteter Rückmeldung den Zustand als unbekannt behandeln.
