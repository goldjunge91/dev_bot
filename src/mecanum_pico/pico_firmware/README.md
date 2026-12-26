# mecanum_pico Firmware (v2)

Firmware for the Raspberry Pi Pico (RP2040) — 4-wheel mecanum drive.
Motor driver: **TB6612FNG** · IMU: **ICM-20948** (SPI) · Interface: **USB-CDC serial**

---

## Feature Overview

| Feature                                          | Status  |
| ------------------------------------------------ | ------  |
| 4× TB6612 motor channels (FL/FR/RL/RR)           | ✅      |
| 4× Quadrature encoder (QEM lookup table)         | ✅      |
| 4× PID velocity controller (derivative-kick fix) | ✅      |
| ICM-20948 IMU via SPI (accel + gyro)             | ✅      |
| Auto-stop watchdog (250 ms default)              | ✅      |
| Raw PWM mode (`o` command)                       | ✅      |
| Runtime PID tuning (`u` command)                 | ✅      |
| Boot banner + degraded-mode IMU fallback         | ✅      |

---

## Serial Command Reference

All commands are CR (`\r`) or LF (`\n`) terminated. Response always ends with `\n`.

| Command   | Format            | Response              | Description                                      |
| --------- | ----------------- | --------------------- | ------------------------------------------------ |
| `m`       | `m fl fr rl rr\r` | *(silent)*            | Set PID target [ticks/frame] for all 4 motors    |
| `o`       | `o fl fr rl rr\r` | `OK\n`                | Raw PWM [-255..255]; disables PID until next `m` |
| `e`       | `e\r`             | `e fl fr rl rr\n`     | Read cumulative encoder ticks                    |
| `r`       | `r\r`             | `OK\n`                | Reset encoders + PID state + stop motors         |
| `u`       | `u Kp Kd Ki Ko\r` | `OK\n`                | Update PID gains at runtime                      |
| `b`       | `b\r`             | `115200\n`            | Get baud rate (informational)                    |
| `i`       | `i\r`             | `ax ay az gx gy gz\n` | Read IMU (accel [g], gyro [dps])                 |
| `i`       | `i\r`             | `IMU_ERROR\n`         | IMU not initialised or read failed               |
| `p`       | `p\r`             | `0\n`                 | Ping / keepalive                                 |
| *unknown* |                   | `ERR\n`               | Parse error                                      |

### Auto-Stop

An all-zero drive command immediately clears all four PWM outputs and resets the PID.
If no `m` or `o` command is received for **250 ms**, the firmware stops both drive modes.
This software timeout depends on the main loop still running.
Configurable via `AUTO_STOP_MS` in `board_config.h`.

---

## Wiring and flashing

Use the [Gubot wiring table](../../../HARDWARE.md#pinbelegung) and
[BOOTSEL procedure](../../../HARDWARE.md#pico-flashen). GPIO numbers in
[board_config.h](include/board_config.h) define the actual build. The rear
wheel pins are reserved pending verification. The IMU uses SPI0.

Build from the repository root with PlatformIO. The entry point is
[src/main.cpp](src/main.cpp) using the Arduino-Pico core.

```bash
pio run -d src/mecanum_pico/pico_firmware -e pico
```

Output relative to this directory is `.pio/build/pico/firmware.uf2`.
Use [serial diagnostics](../../../HARDWARE.md#serieller-test) before ROS.

## PID Tuning

Default gains (from `include/board_config.h`): `Kp=20  Kd=12  Ki=0  Ko=50`

Runtime update without reflashing:

```txt
u 20 12 0 50\r
```

Start with `Ki=0`. Increase `Kp` until oscillation, then back off.
Add `Kd` only if overshoot is a problem. `Ko` scales final output — increase
to reduce sensitivity if PWM saturates at low speeds.

---

## Linux host

Match the exact [USB by-id path](../../../HARDWARE.md#raspberry-pi)
to the board. A generic USB vendor rule can match multiple controllers.

## Troubleshooting

| Symptom                        | Likely cause           | Fix                                                             |
| ------------------------------ | ---------------------- | --------------------------------------------------------------- |
| `IMU_ERROR` on `i`             | Wiring / pin conflict  | Check SPI pins vs motor pins in `board_config.h`                |
| Motor spins wrong direction | Channel or polarity mismatch | Isolate power and verify the driver wiring and wheel order |
| Encoder counts wrong direction | Encoder A/B order | Compare wiring with `include/board_config.h` |
| No USB serial output | Wrong port or cable | Check USB data cable, port ownership and serial monitor after reboot |
