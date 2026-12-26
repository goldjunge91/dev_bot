# Nerf Launcher Firmware (Arduino Pro Micro)

[Gubot flashing guide](../../../HARDWARE.md#pro-micro) · [PlatformIO project](nerf_micro/README.md)

The installed module is a Pro Micro. The firmware build targets the
Leonardo profile. Confirm the actual board, clock, voltage and bootloader
before upload. USB serial and Serial1 are handled in [main.cpp](nerf_micro/src/main.cpp).

## Hardware Configuration (Config.h)

| Component      | Pin   | Note                                      |
| :------------- | :---- | :---------------------------------------- |
| **ESC Left**   | `D2`  | Flywheel Motor 1 (1000-2000us)            |
| **ESC Right**  | `D3`  | Flywheel Motor 2 (1000-2000us)            |
| **Shot Servo** | `D9`  | Continuous Rotation Servo (Pusher)        |
| **Tilt Servo** | `D10` | Tilt servo, mechanical travel unverified |
| **UART TX**    | `TX1` | Debug / Alternative Control               |
| **UART RX**    | `RX1` | Debug / Alternative Control               |

> **Note:** Pin mappings are defined in [nerf_micro/include/Config.h](nerf_micro/include/Config.h).

## Command Interface (Comms.h)

The firmware accepts plain-text commands terminated by a newline (`\n` or `\r`).

### System Safety

| Command  | Description                                                 |
| :------- | :---------------------------------------------------------- |
| `ARM`    | Arms the ESCs. System will beep. **Wait 2s** before firing. |
| `DISARM` | Requests software disarming.              |
| `STOP`   | Alias for `DISARM`. No physical power cutoff.                           |
| `STATUS` | Returns `STATUS: ARMED` or `STATUS: DISARMED`.              |

### Firing Control

| Command          | Description                                                            |
| :--------------- | :--------------------------------------------------------------------- |
| `SHOT <pwr>`     | Initiates full firing sequence. `pwr` (0-100) sets flywheel speed.     |
| `TEST_ESC <pwr>` | Timed ESC test. Firmware limit in `ESC_TEST_LIMIT_MS`. |
| `TEST_SHOT <ms>` | Cycles pusher servo ONLY (no flywheels) for `ms` milliseconds.         |
| `NF`             | "Nudge Forward" - Manually jogs pusher forward.                        |
| `NB`             | "Nudge Back" - Manually jogs pusher backward.                          |

### Tilt Control

Tilt uses a separate servo. Commanded positions have no independent angle feedback.

| Command   | Description                            |
| :-------- | :------------------------------------- |
| `UP <ms>` | Moves tilt UP for `ms` milliseconds.   |
| `DN <ms>` | Moves tilt DOWN for `ms` milliseconds. |
| `TU`      | "Tilt Up" - Small nudge up.            |
| `TD`      | "Tilt Down" - Small nudge down.        |

### Configuration & Calibration

| Command         | Description                                                     |
| :-------------- | :-------------------------------------------------------------- |
| `CAL`           | enters **ESC Calibration Mode**. (outside the flashing procedure)                    |
| `SAVE`          | Prints current configuration settings.                          |
| `PWM <us>`      | Sends raw PWM commands (1000-2000) to ESCs.                     |
| `ZERO_S <us>`   | Sets the "Neutral" pulse width for the Shot/Pusher servo.       |
| `ZERO_T <us>`   | Sets the "Neutral" pulse width for the Tilt servo.              |
| `SET_SHOT <ms>` | Sets the duration of the firing cycle (pusher activation time). |

---

## Maintenance and ROS 2

Calibration can energize hardware. It is outside the firmware verification
procedure. Use only the [isolated serial test](../../../HARDWARE.md#serieller-test)
after upload. `SAVE` prints configuration values. It does not write EEPROM.
See [Comms.cpp](nerf_micro/lib/Comms/Comms.cpp) for command handling and
[FiringFSM.cpp](nerf_micro/lib/FSM/FiringFSM.cpp) for state transitions.

The host package is [nerf_launch_system](../README.md). Check the
[deployment guide](../DEPLOYMENT.md) before connecting to ROS 2.
