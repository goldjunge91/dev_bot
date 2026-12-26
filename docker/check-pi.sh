#!/usr/bin/env bash
# Read-only readiness check for the proposed ARM64 base deployment.
set -u
result=0
missing() {
    printf 'PRÜFEN  %s\n' "$1" >&2
    result=1
}

if [[ -r /proc/device-tree/model ]]; then
    model=$(tr -d '\0' </proc/device-tree/model)
    printf 'Modell  %s\n' "$model"
    [[ $model == *"Raspberry Pi 4"* ]] || missing "Kein Raspberry Pi 4 erkannt"
else
    missing "Kein Raspberry-Pi-Modell im Device Tree gefunden"
fi
kernel=$(uname -m)
arch=$(dpkg --print-architecture 2>/dev/null || echo unbekannt)
printf 'Linux   %s / %s\n' "$kernel" "$arch"
[[ $kernel == aarch64 && $arch == arm64 ]] || missing "ARM64-Kernel und ARM64-Benutzerumgebung erforderlich"

# Do not query a remote daemon via the current Docker context.
local_docker() {
    docker --host unix:///var/run/docker.sock "$@"
}
if command -v docker >/dev/null; then
    local_docker compose version || missing "Docker Compose Plugin fehlt"
    if server=$(local_docker version --format '{{.Server.Os}}/{{.Server.Arch}}'); then
        printf 'Docker  %s\n' "$server"
        [[ $server == linux/arm64 ]] || missing "Lokaler Docker-Server ist kein linux/arm64"
    else
        missing "Lokaler Docker-Server am Standardsocket nicht erreichbar"
    fi
else
    missing "Docker-CLI fehlt"
fi

pico=/dev/serial/by-id/usb-Raspberry_Pi_Pico_50443405786ACA1C-if00
if [[ -c $pico ]]; then
    stat -Lc 'Pico    %n (GID %g, Rechte %a)' "$pico"
    [[ -r $pico && -w $pico ]] || missing "Benutzer hat keinen Lese- und Schreibzugriff auf den Pico"
else
    missing "Pico-Pfad mit preflight.py abgleichen ($pico)"
fi

[[ -s /var/tmp/cyclonedds.xml && -r /var/tmp/cyclonedds.xml ]] ||
    missing "Cyclone-DDS-Datei /var/tmp/cyclonedds.xml prüfen"
if command -v systemctl >/dev/null && [[ -d /run/systemd/system ]]; then
    state=$(systemctl is-active gubot.service 2>/dev/null || true)
    if systemctl is-enabled --quiet gubot.service 2>/dev/null; then
        missing "Vor der Migration nativen Autostart prüfen"
    fi
    printf 'Dienst  gubot.service %s\n' "$state"
    case "$state" in
        inactive|failed) ;;
        *) missing "Vor dem Containerstart gubot.service prüfen und Doppelstart ausschließen" ;;
    esac
else
    missing "Dienststatus unbekannt. Autostart separat prüfen"
fi
printf 'Die Prüfung startet keine Treiber. Andere laufende ROS-Prozesse separat prüfen.\n'
exit "$result"
