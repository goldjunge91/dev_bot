#!/usr/bin/env python3

# Copyright 2026 goldjunge91
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
Nerf Launcher Joystick Control Node.

====================================
Steuert den Nerf-Launcher über einen Xbox/PlayStation Controller.

Hauptfunktionen:
- Arming/Disarming System (LB+RB für 3s halten)
- Tilt Servo Steuerung (LB/RB einzeln)
- Feuer-Befehl (RT)
- Notfall-Disarm (D-Pad beliebige Richtung)

Button Mapping (Xbox Controller):
- 4: LB (Tilt Down / Arming)
- 5: RB (Tilt Up / Arming)
- 6: LT (Flywheel Speed - digital fallback)
- 7: RT (Fire - digital fallback)
- 12-15: D-Pad (Emergency Disarm)

Axis Mapping:
- Axis 5: RT analog (Fire; Ruhe +1.0, gedrückt -1.0)
- Axis 6/7: D-Pad Axes (Emergency Disarm)
"""

import math
import time

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Joy
from std_msgs.msg import Empty, Float64MultiArray


class NerfJoy(Node):
    def __init__(self):
        super().__init__("nerf_joy")

        # Subscriber: Empfängt Joystick-Eingaben
        # Keep just the latest joystick sample.
        self.subscription = self.create_subscription(Joy, "joy", self.joy_callback, 1)
        self.stop_drive = self.create_publisher(Empty, "mecanum_drive_controller/stop", 1)
        self.create_subscription(Empty, "mecanum_drive_controller/stop", self.on_stop, 1)
        self.last_joy = None
        self.require_neutral = True

        # Publisher: Steuert verschiedene Launcher-Komponenten
        # Queue Size 10 = Gut für Echtzeit-Steuerung, alte Befehle werden verworfen
        self.pub_arming = self.create_publisher(
            Float64MultiArray,
            "/arming_controller/commands",
            10,  # Arming/Disarming (Sicherheitssystem)
        )
        self.pub_shooter = self.create_publisher(
            Float64MultiArray,
            "/shooter_controller/commands",
            10,  # Shooter/Pusher (Schussmechanismus)
        )
        self.pub_tilt = self.create_publisher(
            Float64MultiArray,
            "/tilt_controller/commands",
            10,  # Tilt Servo (Neigungswinkel)
        )

        # State Variables
        self.armed_state = False  # Sicherheitszustand: False=Disarmed, True=Armed
        self.pusher_active = False  # Pusher aktiv (während Schuss)
        self.pusher_timer = 0  # Timer für Pusher-Puls (0.5s)

        # Tilt State — Joint-Space (rad), = trigger_joint URDF-Limits ±0.52.
        # Gilt für Sim UND echte Hardware (NerfSystem clampt auf dieselbe Range).
        self.tilt_min = -0.52  # DOWN
        self.tilt_max = 0.52  # UP
        self.tilt_pos = self.tilt_max  # Startposition: UP
        self.tilt_step = 0.05  # Schrittweite für Tilt-Änderungen

        # Arming Logic
        self.arm_button_start_time = 0.0  # Zeitpunkt wenn LB+RB gedrückt
        self.arming_hold_triggered = False  # Verhindert mehrfaches Triggern

        # Debounce/Edge detection
        self.last_buttons = []  # Vorheriger Button-Zustand
        self.last_axes = []  # Vorheriger Achsen-Zustand
        self.last_rt_pressed = False  # Vorheriger RT-Zustand (Flanken-Erkennung)

        # Timer: Läuft mit 20Hz (0.05s) für Pusher-Puls-Verwaltung
        self.create_timer(0.05, self.loop)

    def loop(self):
        """Timer-Callback: Verwaltet Pusher-Puls."""
        if self.last_joy is not None and time.monotonic() - self.last_joy >= 0.25:
            self.stop_all()
            return
        # Handle Pusher Pulse
        if self.pusher_active:
            self.pusher_timer -= 1
            if self.pusher_timer <= 0:
                self.pusher_active = False
                self.publish_shooter(0.0)  # Stoppe Shooter/Pusher nach 0.5s

    def stop_all(self):
        self.on_stop()
        self.stop_drive.publish(Empty())

    def on_stop(self, _msg=None):
        """Revoke even if another node or an earlier process owned the state."""
        self.armed_state = False
        self.require_neutral = True
        self.last_joy = None
        self.arm_button_start_time = 0.0
        self.arming_hold_triggered = False
        self.pusher_active = False
        self.pusher_timer = 0
        self.last_rt_pressed = True
        self.publish_arming(0.0)
        self.publish_shooter(0.0)

    def joy_callback(self, msg):
        """
        Hauptlogik: Verarbeitet alle Joystick-Eingaben.

        Prioritäten:
        1. D-Pad → Notfall-Disarm (höchste Priorität)
        2. LB+RB (3s) → Arming Toggle
        3. LB/RB einzeln → Tilt Control (nur wenn nicht arming)
        4. RT → Fire (nur wenn armed)
        """
        def pressed(idx):
            """Erkennt Button-Press (Flanke 0→1)."""
            return (idx < min(len(msg.buttons), len(self.last_buttons))
                    and msg.buttons[idx] == 1 and self.last_buttons[idx] == 0)

        # --- 1. Arming / Disarming ---
        # Anforderung: D-Pad disarmt sofort (Notfall-Stopp)
        dpad_activity = False

        # Prüfe Standard D-Pad Achsen (6, 7) falls vorhanden
        if len(msg.axes) >= 8:
            if abs(msg.axes[6]) > 0.5 or abs(msg.axes[7]) > 0.5:
                dpad_activity = True

        # Prüfe Buttons (12-15) gemäß User Map
        for b_idx in [12, 13, 14, 15]:
            if b_idx < len(msg.buttons) and msg.buttons[b_idx] == 1:
                dpad_activity = True

        if dpad_activity:
            self.stop_all()
            return

        now = time.monotonic()
        if self.last_joy is not None and now - self.last_joy >= 0.25:
            self.stop_all()
        if (len(msg.buttons) < 6 or len(msg.axes) < 6
                or not all(math.isfinite(a) and abs(a) <= 1.001 for a in msg.axes)):
            self.stop_all()
            return
        self.last_joy = now
        if self.require_neutral:
            if any(msg.buttons) or msg.axes[5] < -0.5:
                return
            self.require_neutral = False
            self.last_buttons = msg.buttons
            self.last_axes = msg.axes
            self.last_rt_pressed = False
            return

        # Anforderung: LB + RB für 3s gehalten → ARM/DISARM Toggle
        # User Map: 4=LB, 5=RB
        if 5 < len(msg.buttons):
            lb_held = msg.buttons[4] == 1
            rb_held = msg.buttons[5] == 1

            if lb_held and rb_held:
                # Beide Buttons gedrückt: Starte/Update Timer
                if self.arm_button_start_time == 0.0:
                    self.arm_button_start_time = now
                elif now - self.arm_button_start_time > 3.0:
                    # 3 Sekunden erreicht: Toggle Arming
                    if not self.arming_hold_triggered:
                        self.armed_state = not self.armed_state
                        val = 1.0 if self.armed_state else 0.0
                        self.publish_arming(val)
                        self.get_logger().info(f"Arming Toggle: {self.armed_state}")
                        self.arming_hold_triggered = True
            else:
                # Buttons losgelassen: Reset Timer
                self.arm_button_start_time = 0.0
                self.arming_hold_triggered = False

                # --- 2. Tilt Controls (Nur wenn NICHT arming) ---
                # Tilt Down: LB (Einzeldruck/Halten)
                # Tilt Up: RB (Einzeldruck/Halten)

                # Joint-Space-Konvention: positiv = UP (Achse in
                # nerf_launcher.urdf.xacro entsprechend orientiert).
                # LB = Tilt Down (−step), RB = Tilt Up (+step) — wie im
                # Button-Mapping oben dokumentiert.
                if pressed(4):  # LB
                    self.tilt_pos = max(self.tilt_min, self.tilt_pos - self.tilt_step)
                    self.publish_tilt(self.tilt_pos)
                    self.get_logger().info(f"Tilt DOWN: {self.tilt_pos:.2f}")

                if pressed(5):  # RB
                    self.tilt_pos = min(self.tilt_max, self.tilt_pos + self.tilt_step)
                    self.publish_tilt(self.tilt_pos)
                    self.get_logger().info(f"Tilt UP: {self.tilt_pos:.2f}")

        # --- 3. Fire (RT) ---
        # Fire liegt bewusst NICHT auf A (Button 0): das ist der
        # teleop_twist_joy Deadman-Button (enable_button: 0) — Fahren-Enable
        # hätte im armed-Zustand jedes Mal einen Schuss ausgelöst.
        # RT wird doppelt erkannt: analoge Achse 5 (Ruhe +1.0, voll gedrückt
        # -1.0) ODER digitaler Button 7 (Fallback für Controller, die die
        # Trigger als Buttons melden).
        rt_pressed = False
        if len(msg.axes) > 5 and msg.axes[5] < -0.5:
            rt_pressed = True
        if len(msg.buttons) > 7 and msg.buttons[7] == 1:
            rt_pressed = True

        if rt_pressed and not self.last_rt_pressed:
            # Sicherheitsprüfungen: Armed
            if self.armed_state:
                self.get_logger().info("FIRE!")
                self.pusher_active = True
                self.pusher_timer = 5  # 0.5s bei 20Hz (5 * 0.05s)
                self.publish_shooter(20.0)
            else:
                self.get_logger().warn("Cannot Fire: System not Armed")

        # Speichere aktuellen Zustand für nächste Iteration
        self.last_buttons = msg.buttons
        self.last_axes = msg.axes
        self.last_rt_pressed = rt_pressed

    def publish_arming(self, val):
        """Sendet Arming-Befehl (0.0=Disarm, 1.0=Arm)."""
        msg = Float64MultiArray()
        msg.data = [float(val)]
        self.pub_arming.publish(msg)

    def publish_shooter(self, speed):
        """Sendet Shooter/Pusher-Geschwindigkeit."""
        msg = Float64MultiArray()
        msg.data = [float(speed)]
        self.pub_shooter.publish(msg)

    def publish_tilt(self, pos):
        """
        Sendet Tilt-Servo Position in Radiant (Joint-Space).

        -0.52 rad = DOWN, +0.52 rad = UP
        """
        msg = Float64MultiArray()
        msg.data = [float(pos)]
        self.pub_tilt.publish(msg)


def main(args=None):
    rclpy.init(args=args)
    node = NerfJoy()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if rclpy.ok():
            node.on_stop()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
