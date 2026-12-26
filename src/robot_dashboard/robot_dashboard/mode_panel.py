"""Mode selector and camera view for the simulated robot."""

import time

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
)


class ModeBar(QFrame):
    def __init__(self, select):
        super().__init__()
        self.setStyleSheet("""
            QPushButton { background: #e2e9ec; color: #26404c; padding: 11px 6px;
                          border-radius: 6px; font-weight: bold; }
            QPushButton:hover { background: #cde1e7; }
            QPushButton:checked { background: #18665f; color: white; }
        """)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for mode, title in (("manual", "Manuell"), ("observe", "Gesichtserkennung"),
                            ("patrol", "Patrouille"), ("map", "Karte && Ziele")):
            button = QPushButton(title)
            button.setCheckable(True)
            button.setFocusPolicy(Qt.NoFocus)
            self.group.addButton(button)
            self.buttons[mode] = button
            button.clicked.connect(lambda _, key=mode: select(key))
            row.addWidget(button, 1)
        self.buttons["manual"].setChecked(True)


class CameraPanel(QFrame):
    def __init__(self):
        super().__init__()
        self.last = float("-inf")
        self.image = None
        self.setObjectName("camera")
        self.setStyleSheet("""
            QFrame#camera { background: #10232c; border-radius: 7px; }
            QLabel { color: #d3eaf0; background: transparent; }
            QPushButton { background: #95d9cd; color: #10232c; padding: 10px 18px;
                          border-radius: 5px; font-weight: bold; }
            QPushButton:disabled { background: #294451; color: #93afba; }
            QPushButton:hover:enabled { background: #b6e8df; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 14, 15, 14)
        top = QHBoxLayout()
        top.addWidget(QLabel("<b>GAZEBO</b>   /   KAMERA"))
        top.addStretch()
        self.status = QLabel()
        self.status.setStyleSheet("color: #95d9cd; font-weight: bold;")
        top.addWidget(self.status)
        layout.addLayout(top)
        self.view = QLabel()
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.view.setMinimumHeight(160)
        self.view.setWordWrap(True)
        self.view.setTextFormat(Qt.PlainText)
        layout.addWidget(self.view, 1)
        self.faces = QLabel()
        self.faces.setTextFormat(Qt.PlainText)
        self.faces.setAlignment(Qt.AlignCenter)
        self.faces.setWordWrap(True)
        layout.addWidget(self.faces)
        controls = QHBoxLayout()
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        controls.addWidget(self.hint, 1)
        self.start = QPushButton("Start")
        self.stop = QPushButton("Stopp")
        for button in (self.start, self.stop):
            button.setFocusPolicy(Qt.NoFocus)
            controls.addWidget(button)
        layout.addLayout(controls)
        self.clear()

    def clear(self, message="Warte auf Kamerabilder …"):
        self.last = float("-inf")
        self.image = None
        self.view.setText(message)
        self.faces.setText("Erkennung wartet")
        self.status.setText("Kein Livebild")

    def frame(self, started, image, detail):
        if image is None:
            self.clear(detail)
            return
        if time.monotonic() - started > 2.5:
            return
        self.last = started
        self.image = QPixmap.fromImage(image)
        self.draw()
        self.status.setText("LIVE  ·  Erkennung aktiv")
        self.faces.setText(detail)

    def draw(self):
        if self.image is not None:
            self.view.setPixmap(self.image.scaled(
                self.view.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.draw()

    def fresh(self):
        return time.monotonic() - self.last <= 2.5

    def controls(self, patrol, state, locked):
        self.start.setVisible(patrol)
        self.stop.setVisible(patrol)
        self.start.setText({"idle": "Start", "run": "Pause", "pause": "Fortsetzen"}[state])
        self.start.setEnabled(not locked and (self.fresh() or state == "run"))
        self.stop.setEnabled(state != "idle")
        if patrol:
            self.hint.setText("Quadratfahrt · 4 × 0,60 m · LiDAR & Odometrie")
        else:
            self.hint.setText("Nur Anzeige · Fahrt und Blaster gesperrt")
