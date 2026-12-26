"""One entry point for the Pi deployment and the isolated Gazebo simulation."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
PYTHON = [sys.executable, "-B"]
COMPOSE = ["docker", "compose", "-p", "gubot-simulation", "-f", "docker/compose.simulation.yaml"]


def run(*args, **kwargs):
    subprocess.run(args, cwd=PROJECT, check=True, **kwargs)


def pi(args):
    if args == ["test"]:
        run(*PYTHON, "-m", "unittest", "discover", "-s", "docker/pi4")
        env = dict(os.environ, GUBOT_PI_IMAGE="gubot-pi4:test", GUBOT_PICO="/dev/null",
                   GUBOT_PICO_GID="0", GUBOT_DDS_FILE="/tmp/gubot-test.xml")
        run("docker", "compose", "-f", "docker/compose.gubot_one.yaml", "config", "-q", env=env)
    else:
        run(*PYTHON, "docker/pi4/ship.py", *args)


def sim(args):
    parser = argparse.ArgumentParser(prog="gubot.py sim")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("build").add_argument("--builder", default="default")
    commands.add_parser("start").add_argument("--gui", action="store_true")
    for action in ("test", "status", "stop", "logs"):
        commands.add_parser(action)
    opts = parser.parse_args(args)
    if opts.action == "build":
        run(*COMPOSE, "config", "-q")
        run("docker", "buildx", "build", "--builder", opts.builder, "--platform", "linux/amd64",
            "--load", "-t", "gubot-simulation:local", "-f", "docker/Dockerfile.simulation", ".")
    elif opts.action == "test":
        for test in ("smoke", "test", "gui-test"):
            print(f"Running simulation check: {test}", flush=True)
            run(*COMPOSE, "run", "--rm", "--no-deps", "-T", "sim", test)
    elif opts.action == "start":
        extra = ["-f", "docker/compose.gui.yaml"] if opts.gui else []
        env = os.environ.copy()
        if opts.gui and hasattr(os, "getuid"):
            env["GUBOT_USER"] = f"{os.getuid()}:{os.getgid()}"
        run(*COMPOSE, *extra, "up", "-d", "--no-build", "--wait", "--wait-timeout", "200", env=env)
    elif opts.action == "stop":
        run(*COMPOSE, "down")
    else:
        run(*COMPOSE, "ps" if opts.action == "status" else "logs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=("pi", "sim"))
    parser.add_argument("command", nargs=argparse.REMAINDER, help="command or --help")
    options = parser.parse_args()
    try:
        (pi if options.target == "pi" else sim)(options.command or ["--help"])
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
    except FileNotFoundError as error:
        sys.exit(str(error))
