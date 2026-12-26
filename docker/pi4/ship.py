"""Deploy a local Buildx or verified GitHub ARM64 build to a Pi over SSH."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import uuid

REPO = "goldjunge91/dev_bot"
WORKFLOW = ".github/workflows/pi4.yml"
HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
SSH_OPTIONS = ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
               "-o", "ConnectTimeout=12", "-o", "ServerAliveInterval=20"]


def output(*args):
    return subprocess.check_output(args, cwd=PROJECT, text=True).strip()


def build(builder):
    rev = output("git", "rev-parse", "HEAD")
    if output("git", "status", "--porcelain", "--", "docker/pi4", "docker/compose.gubot_one.yaml", "src"):
        rev += "-dirty"
    tag = f"gubot-pi4:{rev[:12]}-{uuid.uuid4().hex[:10]}"
    cmd = ["docker", "buildx", "build"]
    if builder:
        cmd.extend(["--builder", builder])
    subprocess.run([*cmd, "--platform", "linux/arm64", "--load", "--build-arg",
                    f"REVISION={rev}", "-t", tag, "-f", "docker/pi4/Dockerfile", "."],
                   check=True, cwd=PROJECT)
    meta = json.loads(output("docker", "image", "inspect", tag))[0]
    if (meta["Os"], meta["Architecture"]) != ("linux", "arm64"):
        raise RuntimeError("Unexpected image platform")
    image = meta["Id"]
    subprocess.run(["docker", "run", "--rm", "--network=none", "--cap-drop=ALL",
                    "--platform", "linux/arm64", image, "smoke"], check=True, timeout=300)
    print(tag, image, flush=True)
    return tag, image


def remote(host, action, *args):
    # The only arguments interpolated by the remote shell are locally checked tokens.
    tokens = (action, *args)
    if not all(re.fullmatch(r"[a-zA-Z0-9._:-]+", arg) for arg in tokens):
        raise ValueError("Invalid remote argument")
    # Send the Compose file as a literal with the standalone transaction script.
    template = (HERE.parent / "compose.gubot_one.yaml").read_bytes()
    payload = b"COMPOSE_TEMPLATE = " + repr(template).encode("ascii") + b"\n"
    subprocess.run(["ssh", *SSH_OPTIONS, host, "python3", "-", *tokens],
                   input=payload + (HERE / "activate.py").read_bytes(), check=True)


def config_digest(tar, tag):
    # Classic Docker reports the config digest, containerd can report the index ID.
    with tarfile.open(tar, "r:") as archive:
        manifest = json.load(archive.extractfile("manifest.json"))
        if len(manifest) != 1 or tag not in (manifest[0].get("RepoTags") or []):
            raise RuntimeError("Archive does not contain exactly the expected tagged image")
        config = archive.extractfile(manifest[0]["Config"]).read()
        return "sha256:" + hashlib.sha256(config).hexdigest()


def checksum(tar):
    sha = hashlib.sha256()
    with tar.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def export_image(folder, tag, image):
    tar = folder / "image.tar"
    subprocess.run(["docker", "image", "save", "-o", str(tar), tag], check=True)
    release = {"tag": tag, "image": image, "config": config_digest(tar, tag),
               "sha256": checksum(tar), "revision": output("git", "rev-parse", "HEAD")}
    (folder / "release.json").write_text(json.dumps(release, indent=2))
    print("Archive SHA-256", release["sha256"])
    return release


def download(folder, run_id):
    run = json.loads(output("gh", "api", f"repos/{REPO}/actions/runs/{run_id}"))
    revision = run["head_sha"]
    if (run["path"] != WORKFLOW or run["conclusion"] != "success"
            or run["event"] not in ("push", "workflow_dispatch")
            or run["head_repository"]["full_name"] != REPO
            or run["head_branch"] not in ("main", "humble_v2")
            or not re.fullmatch("[a-f0-9]{40}", revision)):
        raise RuntimeError("Not a successful trusted Gubot Pi 4 build")
    print(f"Downloading {run['head_branch']} at {revision}", flush=True)
    subprocess.run(["gh", "run", "download", str(run_id), "--repo", REPO,
                    "--name", f"gubot-pi4-{revision}", "--dir", str(folder)], check=True)
    release = json.loads((folder / "release.json").read_text())
    tar = folder / "image.tar"
    if (release["revision"] != revision or
            not re.fullmatch("gubot-pi4:" + revision[:12] + "-[a-f0-9]{10}", release["tag"]) or
            not re.fullmatch("sha256:[a-f0-9]{64}", release["image"]) or
            checksum(tar) != release["sha256"] or
            config_digest(tar, release["tag"]) != release["config"]):
        raise RuntimeError("CI archive verification failed")
    return release


def deploy(host, builder, run_id=None):
    remote(host, "check")
    with tempfile.TemporaryDirectory() as dest:
        folder = Path(dest)
        if run_id is not None:
            release = download(folder, run_id)
        else:
            release = export_image(folder, *build(builder))
        name = output("ssh", *SSH_OPTIONS, host, "mktemp", ".gubot-pi4.XXXXXXXXXX")
        if not re.fullmatch(r"\.gubot-pi4\.[A-Za-z0-9]{10}", name):
            raise RuntimeError("Unexpected upload location")
        try:
            subprocess.run(["scp", *SSH_OPTIONS, "image.tar", f"{host}:{name}"],
                           cwd=dest, check=True)
            remote(host, "deploy", name, release["sha256"], release["image"],
                   release["config"], release["tag"])
        finally:
            subprocess.run(["ssh", *SSH_OPTIONS, host, "unlink", name], check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["build", "check", "deploy", "rollback",
                                           "status", "recover", "stop", "start"])
    parser.add_argument("host", nargs="?", help="SSH alias or user@hostname")
    parser.add_argument("--builder", help="Buildx builder, e.g. desktop-linux")
    parser.add_argument("--run-id", type=int, help="Deploy a verified GitHub Actions build")
    parser.add_argument("--export", type=Path, help="Write a new release directory on build")
    parser.add_argument("--secured", action="store_true",
                        help="Confirm robot secured and actuator power disconnected")
    args = parser.parse_args()
    if args.run_id is not None and (args.action != "deploy" or args.run_id < 1 or args.builder):
        parser.error("--run-id requires deploy without --builder")
    if args.export and args.action != "build":
        parser.error("--export requires build")
    if args.action == "build":
        if args.host:
            parser.error("build runs locally")
        tag, image = build(args.builder)
        if args.export:
            args.export.mkdir(parents=True, exist_ok=False)
            export_image(args.export, tag, image)
        return
    if not re.fullmatch(r"(?:[a-zA-Z0-9_][\w.-]*@)?[a-zA-Z0-9][a-zA-Z0-9.-]*",
                        args.host or ""):
        parser.error("Expected SSH alias or user@hostname")
    if args.action in {"deploy", "rollback", "recover", "start"} and not args.secured:
        parser.error("Secure robot and isolate actuator power before using --secured")
    if args.action == "deploy":
        deploy(args.host, args.builder, args.run_id)
    else:
        remote(args.host, args.action)
    if args.action not in {"check", "status"}:
        remote(args.host, "status")


if __name__ == "__main__":
    main()
