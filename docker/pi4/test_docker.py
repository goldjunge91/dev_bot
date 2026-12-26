"""Test Compose creation without starting ROS, then switch isolated dummy containers."""
import io
import json
import tarfile
from pathlib import Path
import subprocess
import sys
import tempfile

import activate


def check_compose(image, work):
    activate.ROOT = Path(work)
    activate.PICO = Path("/dev/null")
    activate.DDS = activate.ROOT / "test.xml"
    activate.DDS.write_text("<CycloneDDS/>")
    image_id = json.loads(activate.docker("image", "inspect", image))[0]["Id"]
    candidate = activate.prepare(image_id, image)
    try:
        info = activate.inspect(candidate)
        host = info["HostConfig"]
        activate.require(info["State"]["Status"] == "created", "Unexpected container start")
        activate.require(info["Config"]["Cmd"] == ["base"] and
                         info["Config"]["User"] == "gubot", "Wrong base profile")
        activate.require(not host["Privileged"] and host["NetworkMode"] == "host" and
                         host["RestartPolicy"]["Name"] == "no", "Unexpected host settings")
        activate.require([d["PathOnHost"] for d in host["Devices"]] == ["/dev/null"],
                         "Unexpected device mapping")
        activate.require([(m["Destination"], m["RW"]) for m in info["Mounts"]] ==
                         [("/etc/gubot-dds.xml", False)], "Wrong DDS mount")
        print("Compose candidate verified without starting it")
    finally:
        activate.docker("rm", candidate)


def main(image):
    activate.DOCKER = ["docker"]
    ids = []
    with tempfile.TemporaryDirectory() as work:
        activate.STATE = Path(work) / "test.json"
        if sys.platform == "linux":
            check_compose(image, work)
        # Fixture replaces the ROS probe in these three disposable containers only.
        probe = b"#!/bin/sh\n[ \"$1\" = health ]\n"
        fixture = io.BytesIO()
        with tarfile.open(fileobj=fixture, mode="w") as archive:
            script = tarfile.TarInfo("entrypoint")
            script.size = len(probe)
            script.mode = 0o755
            archive.addfile(script, io.BytesIO(probe))

        def create(command):
            cid = activate.docker(
                "create", "--pull=never", "--platform=linux/arm64", "--network=none",
                "--label", activate.LABEL + "=base", "--label", "io.gubot.test=true",
                "--cap-drop=ALL", "--init", "--entrypoint=/bin/sh", image, "-c", command)
            ids.append(cid)
            return cid

        def state():
            return json.loads(activate.STATE.read_text())

        try:
            # Put the probe into the container layer, leaving the image unchanged.
            # No bind mount, host network, robot device, ROS launch or firmware access.
            for _ in range(2):
                cid = create("exec sleep 240")
                subprocess.run(["docker", "cp", "-", cid + ":/"],
                               input=fixture.getvalue(), check=True)
            a, b = ids
            bad = create("exit 42")
            activate.switch({}, a)
            activate.switch(state(), b)
            activate.switch(state(), state()["previous"])
            try:
                activate.switch(state(), bad)
            except RuntimeError as err:
                if "Base exited" not in str(err):
                    raise
            else:
                raise RuntimeError("Bad release incorrectly accepted")
            if state() != {"current": a, "previous": b}:
                raise RuntimeError("Wrong transaction state")
            if [cid for cid in ids if activate.running(cid)] != [a]:
                raise RuntimeError("Wrong running containers")
            print("Docker update, rollback and failed candidate recovery passed")
        finally:
            for cid in ids:
                if activate.inspect(cid)["Config"]["Labels"].get("io.gubot.test") == "true":
                    activate.docker("rm", "--force", cid)


if __name__ == "__main__":
    main(sys.argv[1])
