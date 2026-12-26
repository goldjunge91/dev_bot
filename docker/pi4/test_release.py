"""Run with python3 -m unittest discover -s docker/pi4. No Docker or robot required."""
import hashlib
import io
import tarfile
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import activate
import health
import ship


class SwitchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "release.json"
        self.live = {"old"}
        self.failing = set()
        self.events = []
        self.original = {"current": "old", "previous": "prior"}
        for name, value in (("STATE", self.file), ("running", self.live.__contains__),
                            ("start_checked", self.start), ("stop", self.stop)):
            mock = patch.object(activate, name, value)
            mock.start()
            self.addCleanup(mock.stop)
        activate.save(self.original)

    def start(self, cid):
        self.assertFalse(self.live - {cid}, "two drivers would overlap")
        self.live.add(cid)
        self.events.append("start " + cid)
        if cid in self.failing:
            raise RuntimeError("unhealthy")

    def stop(self, cid):
        if cid:
            self.live.discard(cid)
            self.events.append("stop " + cid)

    def state(self):
        return json.loads(self.file.read_text())

    def test_update_then_manual_rollback(self):
        activate.switch(self.original, "new")
        self.assertEqual(self.state(), {"current": "new", "previous": "old"})
        activate.switch(self.state(), self.state()["previous"])
        self.assertEqual(self.live, {"old"})
        self.assertEqual(self.state(), {"current": "old", "previous": "new"})

    def test_failed_upgrade_restores_previous_without_overlap(self):
        self.failing.add("new")
        with self.assertRaises(RuntimeError):
            activate.switch(self.original, "new")
        self.assertEqual(self.events, ["stop old", "start new", "stop new", "start old"])
        self.assertEqual(self.state(), self.original)
        self.assertEqual(self.live, {"old"})

    def test_failed_first_deploy_stays_off(self):
        self.live.clear()
        self.failing.add("new")
        with self.assertRaises(RuntimeError):
            activate.switch({}, "new")
        self.assertFalse(self.live)
        self.assertIsNone(self.state()["current"])

    def test_previous_intentionally_stopped(self):
        self.live.clear()
        self.failing.add("new")
        with self.assertRaises(RuntimeError):
            activate.switch(self.original, "new")
        self.assertFalse(self.live)

    def test_failed_recovery_keeps_journal(self):
        self.failing.update(["new", "old"])
        with self.assertRaises(RuntimeError):
            activate.switch(self.original, "new")
        self.assertEqual(self.state()["pending"], "new")
        self.assertFalse(self.live)
        self.failing.clear()
        activate.restore(self.state())
        self.assertEqual(self.state(), self.original)
        self.assertEqual(self.live, {"old"})

    def test_interrupted_transaction_restores(self):
        self.live = {"new"}
        activate.restore(dict(self.original, pending="new", was_running=True))
        self.assertEqual(self.state(), self.original)
        self.assertEqual(self.live, {"old"})

    def test_no_previous_release(self):
        with self.assertRaises(RuntimeError):
            activate.switch(self.original, None)
        self.assertEqual(self.events, [])

    @patch.object(activate, "docker")
    def test_invalid_tar_or_architecture_before_switch(self, docker):
        image = "sha256:" + "a" * 64
        tag = "gubot-pi4:0123456789ab-0123456789"
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            activate.load_image(self.file, "wrong", image, image, tag)
        docker.assert_not_called()
        docker.side_effect = ["loaded", json.dumps([{"Id": image, "Architecture": "amd64"}])]
        with self.assertRaisesRegex(RuntimeError, "Wrong Docker image"):
            activate.load_image(self.file, hashlib.sha256(self.file.read_bytes()).hexdigest(),
                                image, image, tag)
        self.assertEqual(self.events, [])


    @patch.object(activate, "docker")
    def test_classic_engine_and_containerd(self, docker):
        tag = "gubot-pi4:0123456789ab-0123456789"
        index, config, wrong = ["sha256:" + x * 64 for x in "abc"]
        digest = hashlib.sha256(self.file.read_bytes()).hexdigest()
        for image in (index, config, wrong):
            meta = {"Id": image, "Os": "linux", "Architecture": "arm64",
                    "Config": {"Entrypoint": ["/entrypoint"], "User": "gubot"}}
            docker.side_effect = ["ok", json.dumps([meta]), "smoke"]
            if image == wrong:
                with self.assertRaisesRegex(RuntimeError, "Wrong Docker image"):
                    activate.load_image(self.file, digest, index, config, tag)
            else:
                loaded = activate.load_image(self.file, digest, index, config, tag)
                self.assertEqual(loaded, image)
                self.assertIn(image, docker.call_args.args)


class RunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name)
        self.rev = "a" * 40
        self.tag = "gubot-pi4:" + self.rev[:12] + "-1234567890"
        self.run = {"path": ship.WORKFLOW, "conclusion": "success", "event": "push",
                    "head_sha": self.rev, "head_repository": {"full_name": ship.REPO},
                    "head_branch": "humble_v2"}

    @patch.object(activate, "docker")
    def test_import_uses_manifest_id_instead_of_runner_config_id(self, docker):
        config = "sha256:" + "c" * 64
        data = json.dumps({"config": {"digest": config}}).encode()
        manifest = "sha256:" + hashlib.sha256(data).hexdigest()
        index = json.dumps({"manifests": [{
            "digest": manifest, "annotations": {
                "io.containerd.image.name": "docker.io/library/" + self.tag,
                "org.opencontainers.image.ref.name": self.tag.rpartition(":")[2],
            }
        }]}).encode()
        tar = self.dest / "image.tar"

        def pack(content):
            with tarfile.open(tar, "w") as archive:
                for path, blob in (("index.json", index), ("blobs/sha256/" + manifest[7:], content)):
                    info = tarfile.TarInfo(path)
                    info.size = len(blob)
                    archive.addfile(info, io.BytesIO(blob))

        pack(data)
        docker.side_effect = ["loaded", json.dumps([{
            "Id": manifest, "Os": "linux", "Architecture": "arm64",
            "Config": {"Entrypoint": ["/entrypoint"], "User": "gubot"}
        }]), "ok"]
        loaded = activate.load_image(tar, ship.checksum(tar), config, config, self.tag)
        self.assertEqual(loaded, manifest)
        self.assertIn(manifest, docker.call_args.args)
        self.assertFalse(activate.matches_manifest(tar, manifest, config, "another-tag"))
        self.assertFalse(activate.matches_manifest(tar, manifest, "sha256:" + "b" * 64, self.tag))
        pack(data + b" ")
        self.assertFalse(activate.matches_manifest(tar, manifest, config, self.tag))

    @patch.object(ship.subprocess, "run")
    @patch.object(ship, "output")
    def test_artifact_roundtrip_and_tamper(self, output, run):
        config = b"example config"
        manifest = json.dumps([{"RepoTags": [self.tag], "Config": "config.json"}]).encode()
        with tarfile.open(self.dest / "image.tar", "w") as archive:
            for name, data in [("manifest.json", manifest), ("config.json", config)]:
                item = tarfile.TarInfo(name)
                item.size = len(data)
                archive.addfile(item, io.BytesIO(data))
        output.return_value = self.rev
        release = ship.export_image(self.dest, self.tag, "sha256:" + "b" * 64)
        output.return_value = json.dumps(self.run)
        self.assertEqual(ship.download(self.dest, 42), release)
        self.assertIn("gubot-pi4-" + self.rev, run.call_args.args[0])
        (self.dest / "image.tar").write_bytes(b"corrupt")
        with self.assertRaisesRegex(RuntimeError, "verification failed"):
            ship.download(self.dest, 42)

    @patch.object(ship.subprocess, "run")
    @patch.object(ship, "output")
    def test_untrusted_or_failed_workflow_blocked_before_download(self, output, run):
        for key, value in [("event", "pull_request"), ("head_branch", "other"),
                           ("path", "other.yml"), ("conclusion", "failure"),
                           ("head_repository", {"full_name": "other/repo"})]:
            output.return_value = json.dumps({**self.run, key: value})
            with self.assertRaisesRegex(RuntimeError, "trusted"):
                ship.download(self.dest, 42)
        run.assert_not_called()

    @patch.object(ship, "build")
    @patch.object(ship, "remote")
    @patch.object(ship, "download")
    @patch.object(ship, "output")
    @patch.object(ship.subprocess, "run")
    def test_ci_deployment_skips_local_build(self, run, output, download, remote, build):
        output.return_value = ".gubot-pi4.0123456789"
        download.return_value = {"tag": self.tag, "image": "id", "config": "cfg", "sha256": "sum"}
        ship.deploy("pi", None, 42)
        build.assert_not_called()
        remote.assert_called_with("pi", "deploy", output.return_value, "sum", "id", "cfg", self.tag)


class GateTests(unittest.TestCase):
    def test_serial(self):
        value = SimpleNamespace(key="device", value=health.PICO)
        status = SimpleNamespace(name="driver: Pico Serial Connection", level=b"\0", values=[value])
        msg = SimpleNamespace(status=[status])
        self.assertTrue(health.connected(msg))
        status.level = b"\1"
        self.assertFalse(health.connected(msg))
        status.level = b"\0"
        value.value = "/wrong"
        self.assertFalse(health.connected(msg))

    def test_controllers(self):
        response = SimpleNamespace(controller=[
            SimpleNamespace(name=name, state="active") for name in health.REQUIRED])
        self.assertTrue(health.active(response))
        response.controller[0].state = "inactive"
        self.assertFalse(health.active(response))

    @patch.object(ship.subprocess, "run")
    def test_unsafe_ssh_argument(self, run):
        with self.assertRaises(ValueError):
            ship.remote("pi", "deploy", "x; echo hello")
        run.assert_not_called()

    @patch.object(activate, "docker")
    def test_unrelated_container_refused(self, docker):
        cid = "b" * 64
        docker.return_value = json.dumps([{"Id": cid, "Config": {"Labels": {}}}])
        with self.assertRaisesRegex(RuntimeError, "unrelated"):
            activate.stop(cid)
        docker.assert_called_once()

    @patch.object(activate, "running", return_value=True)
    @patch.object(activate.time, "sleep")
    @patch.object(activate.subprocess, "run")
    def test_two_consecutive_checks(self, run, sleep, running):
        run.side_effect = [SimpleNamespace(returncode=x, stderr=b'') for x in (0, 1, 0, 0)]
        activate.start_checked("new")
        self.assertEqual(run.call_count, 4)
