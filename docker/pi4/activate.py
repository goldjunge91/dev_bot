"""Pi-side transaction. Sent over SSH as Python source, no checkout on the Pi."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import signal
import subprocess
import sys
import tarfile
import time
import uuid

ROOT = Path.home() / ".local/state/gubot-pi4"
STATE = ROOT / "release.json"
PICO = Path("/dev/serial/by-id/usb-Raspberry_Pi_Pico_50443405786ACA1C-if00")
DDS = Path("/var/tmp/cyclonedds.xml")
LABEL = "io.gubot.pi4"
DOCKER = ["docker", "--host", "unix:///var/run/docker.sock"]


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def docker(*args, timeout=60):
    return subprocess.check_output(
        [*DOCKER, *args], text=True, timeout=timeout, stdin=subprocess.DEVNULL
    ).strip()


def preflight():
    model = Path("/proc/device-tree/model").read_text().rstrip("\0")
    require("Raspberry Pi 4" in model and platform.machine() == "aarch64",
            "Raspberry Pi 4 with a 64-bit OS required")
    require(subprocess.check_output(["dpkg", "--print-architecture"]).strip() == b"arm64",
            "ARM64 Debian/Ubuntu userland required")
    require(docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}") == "linux/arm64",
            "Local ARM64 Docker Engine required")
    require(PICO.is_char_device(), f"Missing Pico {PICO}")
    require(DDS.is_file() and DDS.stat().st_size and os.access(DDS, os.R_OK),
            f"Missing Cyclone DDS configuration {DDS}")
    service = subprocess.run(["systemctl", "is-active", "gubot.service"],
                             capture_output=True, text=True, timeout=10)
    require(service.stdout.strip() in {"inactive", "failed"},
            "Stop or verify native gubot.service first")
    require(subprocess.run(["systemctl", "is-enabled", "gubot.service"],
                           capture_output=True, text=True, timeout=10).returncode != 0,
            "Disable native gubot.service before Docker migration")


def matches_manifest(archive, loaded_id, config, tag):
    """A containerd import can report an OCI manifest instead of Docker's config ID."""
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", loaded_id):
        return False
    try:
        with tarfile.open(archive, "r:") as tar:
            index = json.load(tar.extractfile("index.json"))
            for entry in index["manifests"]:
                if entry["digest"] != loaded_id:
                    continue
                annotations = entry.get("annotations", {})
                if annotations.get("io.containerd.image.name") != "docker.io/library/" + tag:
                    continue
                if annotations.get("org.opencontainers.image.ref.name") != tag.rpartition(":")[2]:
                    continue
                content = tar.extractfile("blobs/sha256/" + loaded_id[7:]).read()
                return ("sha256:" + hashlib.sha256(content).hexdigest() == loaded_id
                        and json.loads(content)["config"]["digest"] == config)
    except (tarfile.TarError, KeyError, ValueError, TypeError):
        return False
    return False


def load_image(archive, digest, image, config, tag):
    require(re.fullmatch(r"sha256:[a-f0-9]{64}", image), "Invalid image ID")
    require(re.fullmatch(r"sha256:[a-f0-9]{64}", config), "Invalid image config ID")
    require(re.fullmatch(r"gubot-pi4:[a-f0-9]{12}-[a-f0-9]{10}", tag), "Unexpected tag")
    sha = hashlib.sha256()
    with archive.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    require(sha.hexdigest() == digest, "Transfer checksum mismatch")
    docker("image", "load", "-i", str(archive), timeout=1800)
    info = json.loads(docker("image", "inspect", tag))[0]
    require(info["Architecture"] == "arm64" and info["Os"] == "linux"
            and (info["Id"] in (image, config) or matches_manifest(archive, info["Id"], config, tag)),
            "Wrong Docker image")
    require(info["Config"]["Entrypoint"] == ["/entrypoint"] and
            info["Config"]["User"] == "gubot", "Wrong image profile")
    docker("run", "--rm", "--network=none", "--cap-drop=ALL", info["Id"], "smoke", timeout=180)
    return info["Id"]


def inspect(cid):
    require(re.fullmatch("[0-9a-f]{64}", cid), "Invalid container ID")
    item = json.loads(docker("container", "inspect", cid))[0]
    require(item["Id"] == cid and item["Config"]["Labels"].get(LABEL) == "base",
            "Refusing to manage an unrelated container")
    return item


def prepare(image, tag):
    token = uuid.uuid4().hex[:12]
    # Snapshot the external DDS settings so rollback restores them too.
    config = ROOT / f"dds-{token}.xml"
    config.write_bytes(DDS.read_bytes())
    config.chmod(0o644)
    template = globals().get("COMPOSE_TEMPLATE")
    if template is None:
        template = (Path(__file__).resolve().parents[1] / "compose.gubot_one.yaml").read_bytes()
    manifest = ROOT / f"compose-{token}.yaml"
    manifest.write_bytes(template)
    env = dict(os.environ, GUBOT_PI_IMAGE=tag, GUBOT_PICO=str(PICO),
               GUBOT_PICO_GID=str(PICO.stat().st_gid), GUBOT_DDS_FILE=str(config))
    project = f"gubot-pi4-{token}"
    subprocess.run([*DOCKER, "compose", "-p", project, "-f", str(manifest),
                    "create", "--no-build", "--pull", "never", "base"],
                   env=env, stdin=subprocess.DEVNULL, check=True, timeout=90)
    cid = docker("ps", "-aq", "--no-trunc", "--filter",
                 f"label=com.docker.compose.project={project}", "--filter", f"label={LABEL}=base")
    require(inspect(cid)["Image"] == image, "Container image ID mismatch")
    return cid


def running(cid):
    return inspect(cid)["State"]["Running"]


def stop(cid):
    if cid and running(cid):
        docker("stop", "--time", "25", cid)
        require(not running(cid), "Controller container did not stop")


def start_checked(cid):
    if not running(cid):
        # Reject another local controller, including a manually launched native stack.
        for comm in Path("/proc").glob("[0-9]*/comm"):
            try:
                require(comm.read_text().strip() != "ros2_control_node"[:15],
                        "Another ros2_control_node is running")
            except (FileNotFoundError, ProcessLookupError):
                continue
        docker("start", cid)
    deadline = time.monotonic() + 100
    successes = 0
    last_error = ""
    while time.monotonic() < deadline:
        require(running(cid), "Base exited during startup")
        result = subprocess.run([*DOCKER, "exec", cid, "/entrypoint", "health"],
                                capture_output=True, timeout=18)
        if result.returncode:
            last_error = result.stderr.decode(errors="replace")[-1200:]
            successes = 0
        else:
            successes += 1
        if successes == 2 and running(cid):
            return
        time.sleep(2)
    raise RuntimeError(f"ROS readiness timeout. Check docker logs {cid[:12]}\n{last_error}")


def save(state):
    tmp = STATE.with_suffix(".tmp")
    with tmp.open("w") as stream:
        json.dump(state, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, STATE)


def restore(state):
    stop(state["pending"])
    if state.get("was_running"):
        try:
            start_checked(state["current"])
        except BaseException:
            stop(state["current"])
            raise
    save({key: state.get(key) for key in ("current", "previous")})


def switch(state, candidate):
    old = state.get("current")
    require(candidate and candidate != old, "No alternative release")
    require(not running(candidate), "Candidate already running")
    pending = dict(state, pending=candidate, was_running=bool(old and running(old)))
    save(pending)
    try:
        stop(old)
        start_checked(candidate)
        save({"current": candidate, "previous": old})
    except BaseException:
        restore(pending)
        print("Switch failed. Prior run state restored.", file=sys.stderr)
        raise


def main(action, *args):
    import fcntl

    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (ROOT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(STATE.read_text()) if STATE.exists() else {}
        if action == "status":
            for key in ("current", "previous", "pending"):
                cid = state.get(key)
                if cid:
                    item = inspect(cid)
                    print(key, item["Name"], item["State"]["Status"], item["Image"], flush=True)
                    if key == "current" and item["State"]["Running"]:
                        docker("exec", cid, "/entrypoint", "health", timeout=18)
                        print("Current ROS readiness OK")
            if not state.get("current"):
                print("No accepted release")
            return
        if action == "stop":
            stop(state.get("pending"))
            stop(state.get("current"))
            if state.get("pending"):
                save({key: state.get(key) for key in ("current", "previous")})
            return
        preflight()
        if action == "recover":
            require(state.get("pending"), "No interrupted transaction")
            restore(state)
            return
        require(not state.get("pending"), "Interrupted deployment. Inspect status and recover")
        if action in ("check", "deploy"):
            docker("compose", "version")
        if action == "check":
            print("Pi 4 base prerequisites OK")
            return
        if action == "deploy":
            archive, digest, image, config, tag = args
            image = load_image(Path(archive), digest, image, config, tag)
            preflight()
            switch(state, prepare(image, tag))
        elif action == "rollback":
            switch(state, state.get("previous"))
        elif action == "start":
            require(state.get("current"), "No accepted release")
            require(not running(state["current"]), "Current release already running")
            try:
                start_checked(state["current"])
            except BaseException:
                stop(state["current"])
                raise
        else:
            raise ValueError(action)


if __name__ == "__main__":
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    os.umask(0o077)
    main(*sys.argv[1:])
