"""Qt panel for the optional Gazebo blaster animation."""

import math
import time

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout

from .blaster_sim import TILT_LIMIT


class BlasterPanel(QFrame):
    def __init__(self, action, tilt):
        super().__init__()
        self.action = action
        self.tilt = tilt
        self.state = ""
        self.last = float("-inf")
        self.setObjectName("nerf")
        self.setStyleSheet("""
            QFrame#nerf { background: #142e39; border-radius: 7px; }
            QLabel { color: #e2f5fa; background: transparent; }
            QPushButton { background: #31505d; color: white; font-weight: bold;
                          border-radius: 5px; padding: 9px 14px; }
            QPushButton:hover { background: #426979; }
            QPushButton:pressed { background: #223f4b; }
            QPushButton#shot, QPushButton#enable { background: #95d9cd; color: #10232c; }
            QPushButton#shot:hover, QPushButton#enable:hover { background: #bcf5ec; }
            QPushButton:disabled, QPushButton#shot:disabled, QPushButton#enable:disabled
                { background: #263f49; color: #90a5ae; }
            QSlider::groove:horizontal { height: 5px; background: #496574; }
            QSlider::handle:horizontal { width: 16px; margin: -6px 0;
                                         border-radius: 8px; background: #95d9cd; }
            QSlider::handle:horizontal:disabled { background: #879ca6; }
        """)
        card = QVBoxLayout(self)
        card.setContentsMargins(18, 14, 18, 14)
        card.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(QLabel("<b>NERF BLASTER</b> &nbsp; / &nbsp; GAZEBO"))
        top.addStretch()
        self.speed = QLabel("Wheels  —")
        self.speed.setStyleSheet("color: #c1dce5; margin-right: 14px;")
        top.addWidget(self.speed)
        self.status = QLabel()
        self.status.setStyleSheet("font-weight: bold; color: #ffc98b;")
        top.addWidget(self.status)
        card.addLayout(top)

        row = QHBoxLayout()
        self.actual = QLabel()
        self.actual.setMinimumWidth(112)
        row.addWidget(self.actual)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(-298, 298)
        self.slider.setSingleStep(10)
        self.slider.setPageStep(50)
        self.slider.setToolTip("Tilt the Gazebo model between −29.8° and +29.8°")
        row.addWidget(self.slider, 1)
        self.target = QLabel("0.0°")
        self.target.setAlignment(Qt.AlignCenter)
        self.target.setFixedWidth(66)
        row.addWidget(self.target)
        self.center = QPushButton("Center")
        row.addWidget(self.center)
        card.addLayout(row)

        buttons = QHBoxLayout()
        self.enable = QPushButton("Enable blaster")
        self.enable.setObjectName("enable")
        self.wheels = QPushButton("Wheel test · 2 s")
        self.shot = QPushButton("Simulate shot")
        self.shot.setObjectName("shot")
        self.cancel = QPushButton("Stop && lock")
        for button in (self.enable, self.wheels, self.shot, self.cancel):
            button.setFocusPolicy(Qt.NoFocus)
            buttons.addWidget(button, 1)
        card.addLayout(buttons)
        self.keys = QLabel()
        self.keys.setStyleSheet("color: #b6d7e1; font-size: 13px;")
        self.keys.setAlignment(Qt.AlignCenter)
        self.keys.setWordWrap(True)
        self.set_source("keyboard")
        card.addWidget(self.keys)
        self.enable.clicked.connect(lambda: self.request("enable"))
        self.wheels.clicked.connect(lambda: self.request("spin"))
        self.shot.clicked.connect(lambda: self.request("shot"))
        self.cancel.clicked.connect(self.stop)
        self.center.clicked.connect(lambda: self.slider.setValue(0))
        self.slider.valueChanged.connect(self.change_tilt)
        self.receive("Waiting for Gazebo||")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_status)
        self.timer.start(250)

    def set_source(self, source):
        if source == "xbox":
            self.keys.setText("LB + RB  Hold 3 s to enable / lock    ·    LB / RB  Tilt ↓ / ↑"
                              "    ·    RT  Simulate shot    ·    D-pad  Stop & lock")
        else:
            self.keys.setText("2  Enable    ·    1  Lock    ·    T/G  Tilt    ·    C  Center    ·    "
                              "R/F  Wheels ±    ·    V  Test    ·    Space  Shot")

    def request(self, name):
        if self.window().isActiveWindow():
            self.action(name)
            self.render("Pending")

    def change_tilt(self, value):
        self.target.setText(f"{value / 10:.1f}°")
        if self.state == "Ready" and self.window().isActiveWindow():
            angle = math.radians(value / 10)
            self.tilt(min(TILT_LIMIT, max(-TILT_LIMIT, angle)))

    def handle_key(self, key):
        """Use the same interlocks as clicks. Never invoke the hardware teleop script."""
        buttons = {Qt.Key_1: self.cancel, Qt.Key_2: self.enable, Qt.Key_C: self.center,
                   Qt.Key_V: self.wheels, Qt.Key_Space: self.shot}
        if key in buttons:
            buttons[key].click()
        elif self.state == "Ready":
            if key in (Qt.Key_T, Qt.Key_G):
                step = round(math.degrees(0.05) * 10)
                self.slider.setValue(self.slider.value() + (step if key == Qt.Key_T else -step))
            elif key in (Qt.Key_R, Qt.Key_F):
                self.action("faster" if key == Qt.Key_R else "slower")

    def stop(self):
        self.action("lock")
        self.render("Locked")

    def check_status(self):
        if time.monotonic() - self.last > 1.0:
            self.render("No feedback")
            self.actual.setText("Tilt   —")

    def receive(self, report):
        state, _, payload = report.partition("|")
        value, _, speed = payload.partition("|")
        percent, _, target = speed.partition("|")
        self.speed.setText(f"Wheels  {percent}%" if percent and value else "Wheels  —")
        try:
            angle = float(value)
        except ValueError:
            angle = math.nan
        self.last = time.monotonic()
        if math.isfinite(angle):
            self.actual.setText(f"Tilt   {angle:+.1f}°")
            try:
                position = float(target) if target else angle
            except ValueError:
                position = math.nan
            if math.isfinite(position) and not self.slider.isSliderDown() and (
                    target or state in ("Locked", "Motion locked", "D-pad lock", "Xbox disconnected")):
                self.slider.blockSignals(True)
                self.slider.setValue(round(position * 10))
                self.slider.blockSignals(False)
                self.target.setText(f"{self.slider.value() / 10:.1f}°")
        else:
            self.actual.setText("Tilt   —")
        self.render(state)

    def render(self, state):
        if state == self.state:
            return
        self.state = state
        ready = state == "Ready"
        self.status.setText(state)
        color = "#95d9cd" if ready else "#ffc98b"
        self.status.setStyleSheet(f"font-weight: bold; color: {color};")
        self.enable.setEnabled(state == "Locked")
        self.cancel.setEnabled(ready or state in ("Pending", "Spin-up", "Pusher",
                                                  "Stopping", "Wheel test"))
        for widget in (self.wheels, self.shot, self.slider, self.center):
            widget.setEnabled(ready)
