"""Opt-in ROS Humble integration test. Linux, no physical Pico allowed."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time


def simulate(fd, result):
    buf = b""
    while True:
        try:
            buf += os.read(fd, 1024)
            while b"\r" in buf:
                line, buf = buf.split(b"\r", 1)
                if line == b"e":
                    result["reads"] += 1
                    os.write(fd, b"e 0 0 0 0\n")
                elif line == b"i":
                    os.write(fd, b"0 0 1 0 0 0\n")
                elif line.startswith(b"m "):
                    if line.split()[1:] != [b"0"] * 4:
                        result["motion"] = True
                elif line:
                    os.write(fd, b"OK\n")
        except OSError:
            return


def main():
    import pty
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    import tty
    import health
    from ament_index_python.packages import get_package_share_directory

    if Path(health.PICO).exists() or os.environ.get("ROS_LOCALHOST_ONLY") != "1":
        raise RuntimeError("Run on an isolated Linux test host without the real Pico")
    folder = Path(get_package_share_directory("gubot_bringup")) / "launch"
    master, slave = pty.openpty()
    tty.setraw(slave)
    device = os.ttyname(slave)
    result = {"reads": 0, "motion": False}
    threading.Thread(target=simulate, args=(master, result), daemon=True).start()
    try:
        # Keep the actual launch defaults and override only the simulated serial port.
        with tempfile.TemporaryDirectory() as work:
            for name in ("launch_all_real.launch.py", "preflight.py"):
                text = (folder / name).read_text().replace(health.PICO, device)
                (Path(work) / name).write_text(text)
            health.PICO = device
            cmd = ["ros2", "launch", str(Path(work) / "launch_all_real.launch.py"),
                   "drive_device:=" + device, "use_nerf_hardware:=false", "auto_arm:=false"]
            proc = subprocess.Popen(cmd, start_new_session=True)
            try:
                deadline = time.monotonic() + 75
                while not health.owns_pico():
                    if proc.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError(f"No driver for {device}, responses {result}")
                    time.sleep(0.25)
                time.sleep(6)
                # Run probes as separate processes like docker exec. Importing ROS in
                # this interpreter can block the serial emulator beyond the 50 ms timeout.
                probe = [sys.executable, "-c",
                         "import health, sys; health.PICO = sys.argv[1]; health.health()", device]
                for _ in range(2):
                    subprocess.run(probe, cwd=Path(__file__).parent, check=True, timeout=18)
                if not result["reads"] or result["motion"]:
                    raise RuntimeError(str(result))
                print("PTY readiness passed", result)
                if "--disconnect" in sys.argv:
                    os.close(master)
                    master = None
                    time.sleep(2)
                    failure = subprocess.run(probe, cwd=Path(__file__).parent, timeout=18,
                                             text=True, capture_output=True)
                    if failure.returncode == 0 or not any(msg in failure.stderr for msg in (
                            "Local controller has no Pico", "No controller manager",
                            "Missing controllers or fresh data")):
                        raise RuntimeError(f"Unexpected disconnect result {failure.stderr}")
                    print("PTY disconnect correctly rejected")
            finally:
                if proc.poll() is None:
                    proc.send_signal(signal.SIGINT)
                    try:
                        proc.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait()
            if health.owns_pico():
                raise RuntimeError("Driver still has the device open")
    finally:
        os.close(slave)
        if master is not None:
            os.close(master)


if __name__ == "__main__":
    main()
