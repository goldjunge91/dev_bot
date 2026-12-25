"""Read an Xbox-compatible gamepad without sending controller commands.

The public sample is ``(forward, left, yaw, lb)``. Positive axes mean forward,
left, and counter-clockwise yaw. ``read`` never waits for a new sample and
returns ``None`` when the controller is absent or a WSL sample has gone stale.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.util
import os
import platform
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import NamedTuple, Optional, Sequence, Tuple


class GamepadSample(NamedTuple):
    forward: float
    left: float
    yaw: float
    lb: bool
    rb: bool = False
    rt: float = 0.0
    dpad: bool = False

    @property
    def drive(self) -> Tuple[float, float, float, bool]:
        return self.forward, self.left, self.yaw, self.lb


_XINPUT_LEFT_SHOULDER = 0x0100
_XINPUT_RIGHT_SHOULDER = 0x0200
_XINPUT_DPAD = 0x000F
_DEFAULT_STALE_AFTER = 0.25


def _normalize_axis(value: int) -> float:
    """Normalize a signed XInput/SDL stick axis without applying a dead zone."""
    value = int(value)
    magnitude = abs(value)
    max_value = 32768 if value < 0 else 32767
    normalized = min(1.0, magnitude / float(max_value))
    return -normalized if value < 0 else normalized


def _decode_xinput(buttons: int, thumb_lx: int, thumb_ly: int, thumb_rx: int,
                   right_trigger: int = 0) -> GamepadSample:
    """Map XInput stick values to the teleop convention."""
    return GamepadSample(
        _normalize_axis(thumb_ly),
        _normalize_axis(-thumb_lx),
        _normalize_axis(-thumb_rx),
        bool(int(buttons) & _XINPUT_LEFT_SHOULDER),
        bool(buttons & _XINPUT_RIGHT_SHOULDER),
        right_trigger / 255.0,
        bool(buttons & _XINPUT_DPAD),
    )


def _decode_sdl(left_x: int, left_y: int, right_x: int, left_bumper: bool,
                right_bumper=False, right_trigger=0, dpad=False) -> GamepadSample:
    """Map SDL axes, whose upward Y values are negative, to teleop signs."""
    return GamepadSample(
        _normalize_axis(-left_y),
        _normalize_axis(-left_x),
        _normalize_axis(-right_x),
        bool(left_bumper),
        bool(right_bumper),
        max(0, right_trigger) / 32767.0,
        bool(dpad),
    )


def _fresh_sample(
    sample: Optional[GamepadSample],
    sample_time: Optional[float],
    *,
    now: Optional[float] = None,
    stale_after: float = _DEFAULT_STALE_AFTER,
) -> Optional[GamepadSample]:
    """Return a recent sample, dropping missing, future, or stale data."""
    if sample is None or sample_time is None:
        return None
    current_time = time.monotonic() if now is None else now
    age = current_time - sample_time
    if age < 0.0 or age > stale_after:
        return None
    return sample


class _Backend:
    def read(self) -> Optional[GamepadSample]:
        raise NotImplementedError

    def close(self) -> None:
        pass


class _XInputGamepad(ctypes.Structure):
    _fields_ = [
        ("buttons", ctypes.c_ushort),
        ("left_trigger", ctypes.c_ubyte),
        ("right_trigger", ctypes.c_ubyte),
        ("thumb_lx", ctypes.c_short),
        ("thumb_ly", ctypes.c_short),
        ("thumb_rx", ctypes.c_short),
        ("thumb_ry", ctypes.c_short),
    ]


class _XInputState(ctypes.Structure):
    _fields_ = [("packet_number", ctypes.c_uint32), ("gamepad", _XInputGamepad)]


class _XInputBackend(_Backend):
    """Native Windows XInput polling. XInputGetState is read-only and nonblocking."""

    def __init__(self) -> None:
        self._dll = None
        self._get_state = None
        for dll_name in ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"):
            try:
                dll = ctypes.WinDLL(dll_name)
                get_state = dll.XInputGetState
                get_state.argtypes = [ctypes.c_uint32, ctypes.POINTER(_XInputState)]
                get_state.restype = ctypes.c_uint32
                self._dll = dll
                self._get_state = get_state
                break
            except (AttributeError, OSError):
                continue
        if self._get_state is None:
            raise OSError("XInput is not available")

    def read(self) -> Optional[GamepadSample]:
        assert self._get_state is not None
        for user_index in range(4):
            state = _XInputState()
            if self._get_state(user_index, ctypes.byref(state)) == 0:
                gamepad = state.gamepad
                return _decode_xinput(
                    gamepad.buttons, gamepad.thumb_lx, gamepad.thumb_ly, gamepad.thumb_rx,
                    gamepad.right_trigger
                )
        return None


_WSL_POWERSHELL_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$source = @'
using System;
using System.Runtime.InteropServices;
namespace GamepadReader {
    [StructLayout(LayoutKind.Sequential)]
    public struct Gamepad {
        public ushort wButtons;
        public byte bLeftTrigger;
        public byte bRightTrigger;
        public short sThumbLX;
        public short sThumbLY;
        public short sThumbRX;
        public short sThumbRY;
    }
    [StructLayout(LayoutKind.Sequential)]
    public struct State {
        public uint dwPacketNumber;
        public Gamepad Gamepad;
    }
    public static class Native {
        [DllImport("xinput1_4.dll", EntryPoint = "XInputGetState")]
        public static extern uint GetState(uint userIndex, out State state);
    }
}
'@
Add-Type -TypeDefinition $source
while ([Console]::In.ReadLine() -eq 'read') {
    $state = New-Object GamepadReader.State
    $result = [GamepadReader.Native]::GetState(0, [ref]$state)
    if ($result -eq 0) {
        $gamepad = $state.Gamepad
        $line = '{0},{1},{2},{3},{4}' -f $gamepad.wButtons, $gamepad.sThumbLX, $gamepad.sThumbLY, $gamepad.sThumbRX, $gamepad.bRightTrigger
        [Console]::Out.WriteLine($line)
    } else {
        [Console]::Out.WriteLine('none')
    }
    [Console]::Out.Flush()
}
"""


class _WslXInputBackend(_Backend):
    """Keep a PowerShell XInput reader alive and consume its latest sample."""

    def __init__(self, stale_after: float = _DEFAULT_STALE_AFTER) -> None:
        powershell = shutil.which("powershell.exe")
        if not powershell:
            raise OSError("powershell.exe is not available through WSL interop")

        encoded_script = base64.b64encode(_WSL_POWERSHELL_SCRIPT.encode("utf-16le")).decode("ascii")
        self._process = subprocess.Popen(
            [powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded_script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self._lock = threading.Lock()
        self._sample: Optional[GamepadSample] = None
        self._sample_time: Optional[float] = None
        self._stale_after = stale_after
        self._closed = False
        self._reader = threading.Thread(target=self._read_output, name="xinput-reader", daemon=True)
        self._reader.start()

    @staticmethod
    def _parse_line(line: str) -> Optional[GamepadSample]:
        line = line.strip()
        if not line or line.lower() == "none":
            return None
        values = line.split(",")
        if len(values) != 5:
            return None
        try:
            buttons, thumb_lx, thumb_ly, thumb_rx, rt = (int(value) for value in values)
        except ValueError:
            return None
        if not 0 <= rt <= 255 or not 0 <= buttons <= 65535:
            return None
        return _decode_xinput(buttons, thumb_lx, thumb_ly, thumb_rx, rt)

    def _read_output(self) -> None:
        process = self._process
        stream = process.stdout
        if stream is None:
            return
        try:
            # One request at a time prevents replay of buffered stick positions.
            while not self._closed:
                requested = time.monotonic()
                process.stdin.write("read\n")
                process.stdin.flush()
                line = stream.readline()
                if not line:
                    break
                sample = self._parse_line(line)
                with self._lock:
                    if self._closed:
                        break
                    self._sample = sample
                    self._sample_time = requested
                time.sleep(0.03)
        except (OSError, ValueError):
            pass
        finally:
            with self._lock:
                self._sample = None
                self._sample_time = None

    def read(self) -> Optional[GamepadSample]:
        if self._closed or self._process.poll() is not None:
            return None
        with self._lock:
            return _fresh_sample(self._sample, self._sample_time, stale_after=self._stale_after)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        process = self._process
        if process.stdin is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
        if process.poll() is None:
            try:
                process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                try:
                    process.terminate()
                    process.wait(timeout=0.3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=0.3)
        self._reader.join(timeout=0.3)
        if process.stdout is not None:
            process.stdout.close()


class _SDLGameControllerBackend(_Backend):
    """Read an SDL2-mapped game controller on Linux."""

    _SDL_INIT_GAMECONTROLLER = 0x00002000
    _SDL_AXIS_LEFTX = 0
    _SDL_AXIS_LEFTY = 1
    _SDL_AXIS_RIGHTX = 2
    _SDL_BUTTON_LEFTSHOULDER = 9
    _SDL_BUTTON_RIGHTSHOULDER = 10
    _SDL_BUTTON_DPAD = (11, 12, 13, 14)
    _SDL_AXIS_TRIGGERRIGHT = 5

    def __init__(self) -> None:
        library_name = ctypes.util.find_library("SDL2-2.0") or ctypes.util.find_library("SDL2")
        if not library_name:
            raise OSError("SDL2 is not installed")
        self._sdl = ctypes.CDLL(library_name)
        self._bind_functions()
        if self._sdl.SDL_InitSubSystem(self._SDL_INIT_GAMECONTROLLER) != 0:
            raise OSError("SDL2 game controller subsystem failed to initialize")
        self._initialized = True
        self._controller = None
        self._open_controller()

    def _bind_functions(self) -> None:
        self._sdl.SDL_InitSubSystem.argtypes = [ctypes.c_uint32]
        self._sdl.SDL_InitSubSystem.restype = ctypes.c_int
        self._sdl.SDL_QuitSubSystem.argtypes = [ctypes.c_uint32]
        self._sdl.SDL_QuitSubSystem.restype = None
        self._sdl.SDL_PumpEvents.argtypes = []
        self._sdl.SDL_PumpEvents.restype = None
        self._sdl.SDL_NumJoysticks.argtypes = []
        self._sdl.SDL_NumJoysticks.restype = ctypes.c_int
        self._sdl.SDL_IsGameController.argtypes = [ctypes.c_int]
        self._sdl.SDL_IsGameController.restype = ctypes.c_int
        self._sdl.SDL_GameControllerOpen.argtypes = [ctypes.c_int]
        self._sdl.SDL_GameControllerOpen.restype = ctypes.c_void_p
        self._sdl.SDL_GameControllerGetAttached.argtypes = [ctypes.c_void_p]
        self._sdl.SDL_GameControllerGetAttached.restype = ctypes.c_int
        self._sdl.SDL_GameControllerGetAxis.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self._sdl.SDL_GameControllerGetAxis.restype = ctypes.c_int16
        self._sdl.SDL_GameControllerGetButton.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self._sdl.SDL_GameControllerGetButton.restype = ctypes.c_uint8
        self._sdl.SDL_GameControllerClose.argtypes = [ctypes.c_void_p]
        self._sdl.SDL_GameControllerClose.restype = None

    def _open_controller(self) -> None:
        self._sdl.SDL_PumpEvents()
        if self._controller and self._sdl.SDL_GameControllerGetAttached(self._controller):
            return
        if self._controller:
            self._sdl.SDL_GameControllerClose(self._controller)
            self._controller = None
        for index in range(self._sdl.SDL_NumJoysticks()):
            if self._sdl.SDL_IsGameController(index):
                controller = self._sdl.SDL_GameControllerOpen(index)
                if controller:
                    self._controller = controller
                    return

    def read(self) -> Optional[GamepadSample]:
        self._open_controller()
        if not self._controller:
            return None
        left_x = int(self._sdl.SDL_GameControllerGetAxis(self._controller, self._SDL_AXIS_LEFTX))
        left_y = int(self._sdl.SDL_GameControllerGetAxis(self._controller, self._SDL_AXIS_LEFTY))
        right_x = int(self._sdl.SDL_GameControllerGetAxis(self._controller, self._SDL_AXIS_RIGHTX))
        rt = self._sdl.SDL_GameControllerGetAxis(self._controller, self._SDL_AXIS_TRIGGERRIGHT)

        def pressed(button):
            return bool(self._sdl.SDL_GameControllerGetButton(self._controller, button))

        return _decode_sdl(left_x, left_y, right_x, pressed(self._SDL_BUTTON_LEFTSHOULDER),
                           pressed(self._SDL_BUTTON_RIGHTSHOULDER), rt,
                           any(pressed(button) for button in self._SDL_BUTTON_DPAD))

    def close(self) -> None:
        controller = self._controller
        if controller:
            self._sdl.SDL_GameControllerClose(controller)
            self._controller = None
        if getattr(self, "_initialized", False):
            self._sdl.SDL_QuitSubSystem(self._SDL_INIT_GAMECONTROLLER)
            self._initialized = False


def _is_wsl() -> bool:
    if "WSL_INTEROP" in os.environ or "WSL_DISTRO_NAME" in os.environ:
        return True
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8").lower()
    except OSError:
        return False


class Gamepad:
    """Nonblocking, read-only Xbox-style gamepad interface.

    ``read`` returns ``None`` if no controller is connected or a WSL reader
    has failed/stopped producing fresh samples. Otherwise it returns
    ``(forward, left, yaw, lb)`` with the three axes clamped to ``[-1, 1]``.
    """

    def __init__(self, *, _backends: Optional[Sequence[_Backend]] = None) -> None:
        self._closed = False
        if _backends is not None:
            self._backends = list(_backends)
        else:
            self._backends = self._create_backends()

    @staticmethod
    def _create_backends() -> list[_Backend]:
        system = platform.system()
        backends = []
        if system == "Windows":
            try:
                backends.append(_XInputBackend())
            except OSError:
                pass
        elif system == "Linux" and _is_wsl():
            try:
                backends.append(_WslXInputBackend())
            except (OSError, subprocess.SubprocessError):
                pass
            try:
                backends.append(_SDLGameControllerBackend())
            except OSError:
                pass
        elif system == "Linux":
            try:
                backends.append(_SDLGameControllerBackend())
            except OSError:
                pass
        return backends

    def read(self) -> Optional[Tuple[float, float, float, bool]]:
        """Return just the driving controls for existing callers."""
        sample = self.read_full()
        return sample.drive if sample is not None else None

    def read_full(self) -> Optional[GamepadSample]:
        """Read drive and simulation inputs together from a single controller."""
        if self._closed:
            return None
        for backend in self._backends:
            try:
                sample = backend.read()
            except (OSError, RuntimeError, ValueError):
                sample = None
            if sample is not None:
                pad = GamepadSample(*sample)
                return pad._replace(
                    forward=max(-1.0, min(1.0, float(pad.forward))),
                    left=max(-1.0, min(1.0, float(pad.left))),
                    yaw=max(-1.0, min(1.0, float(pad.yaw))),
                    lb=bool(pad.lb),
                )
        return None

    def close(self) -> None:
        """Close readers and release SDL/XInput helper resources."""
        if self._closed:
            return
        self._closed = True
        for backend in self._backends:
            try:
                backend.close()
            except (OSError, RuntimeError, subprocess.SubprocessError):
                pass
        self._backends.clear()


__all__ = ["Gamepad", "GamepadSample"]
