"""Interactive occupancy grid. Selecting points never starts motion."""

import math

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QImage, QPainter, QPen
from PyQt5.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .maps import free, map_files, transform


class Grid(QWidget):
    clicked = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(190)
        self.grid = self.pose = self.image = None
        self.points = []

    def receive(self, grid):
        w, h = grid.info.width, grid.info.height
        if not w or not h or len(grid.data) != w*h or grid.info.resolution <= 0:
            return
        self.grid = grid
        pixels = grid.data.tobytes()
        image = QImage(pixels, w, h, w, QImage.Format_Indexed8).copy()
        image.setColorTable([QColor("#607680" if i > 100 else
                                    "#142731" if i >= 25 else "#e4ece8").rgb()
                             for i in range(256)])
        self.image = image.mirrored(False, True)
        self.update()

    def bounds(self):
        w, h = self.image.width(), self.image.height()
        scale = min(self.width()/w, self.height()/h)
        return QRectF((self.width()-w*scale)/2, (self.height()-h*scale)/2, w*scale, h*scale)

    def pixel(self, point):
        r = self.bounds()
        x, y = transform(self.grid.info, *point, inverse=True)
        return QPointF(r.left()+x*r.width()/self.grid.info.width,
                       r.bottom()-y*r.height()/self.grid.info.height)

    def mousePressEvent(self, event):
        if not self.grid or event.button() != Qt.LeftButton:
            return
        r = self.bounds()
        x = (event.x()-r.left())*self.grid.info.width/r.width()
        y = (r.bottom()-event.y())*self.grid.info.height/r.height()
        self.clicked.emit(transform(self.grid.info, x, y))

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#10232c"))
        p.setRenderHint(QPainter.Antialiasing)
        if not self.image:
            p.setPen(Qt.white)
            p.drawText(self.rect(), Qt.AlignCenter, "Warte auf /map …")
            return
        p.drawImage(self.bounds(), self.image)
        for i, point in enumerate(self.points, 1):
            pos = self.pixel(point)
            p.setBrush(QColor("#f7b762"))
            p.setPen(QColor("#382211"))
            p.drawEllipse(pos, 10, 10)
            p.drawText(QRectF(pos.x()-10, pos.y()-10, 20, 20), Qt.AlignCenter, str(i))
        if self.pose:
            pos = self.pixel(self.pose[:2])
            angle = self.pose[2] - 2*math.atan2(self.grid.info.origin.orientation.z,
                                                self.grid.info.origin.orientation.w)
            p.setBrush(QColor("#08a795"))
            p.setPen(QPen(QColor("#073a40"), 2))
            p.drawEllipse(pos, 7, 7)
            p.drawLine(pos, pos + QPointF(14*math.cos(angle), -14*math.sin(angle)))


class MapPanel(QFrame):
    def __init__(self, mode, request):
        super().__init__()
        self.running = self.busy = self.locked = False
        self.available = 0
        self.expiry = QTimer(self)
        self.expiry.setSingleShot(True)
        self.expiry.timeout.connect(lambda: self.services(0))
        self.setStyleSheet("""
            QFrame { background: #10232c; color: #d3eaf0; border-radius: 6px; }
            QPushButton, QComboBox { background: #95d9cd; color: #10232c; padding: 8px;
                                    border-radius: 4px; font-weight: bold; }
            QPushButton:disabled { background: #294451; color: #93afba; }
            QPushButton:hover:enabled { background: #b6e8df; }
        """)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        bar.addWidget(QLabel("SLAM · Kartierung" if mode == "slam" else "AMCL · Karte"))
        self.files = QComboBox()
        bar.addStretch()
        bar.addWidget(self.files)
        self.load = QPushButton("Laden")
        self.save = QPushButton("Speichern")
        bar.addWidget(self.load)
        bar.addWidget(self.save)
        self.load.setVisible(mode == "map")
        self.files.setVisible(mode == "map")
        self.grid = Grid()
        self.grid.clicked.connect(self.choose)
        layout.addWidget(self.grid, 1)
        self.message = QLabel("Freie Fläche anklicken · letzter Punkt ist das Einzelziel")
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.PlainText)
        layout.addWidget(self.message)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.count = QLabel()
        row.addWidget(self.count, 1)
        self.undo = QPushButton("Zurück")
        self.clear = QPushButton("Leeren")
        self.go = QPushButton("Ziel anfahren")
        self.stop = QPushButton("Stopp")
        for button in (self.undo, self.clear, self.go, self.stop):
            row.addWidget(button)
            button.setFocusPolicy(Qt.NoFocus)
        self.undo.clicked.connect(lambda: self.remove(False))
        self.clear.clicked.connect(lambda: self.remove(True))

        def send(command):
            self.busy = True
            self.message.setText("Kartendienst wird abgefragt …")
            self.refresh()
            request(command)

        self.save.clicked.connect(lambda: send("save"))
        self.load.clicked.connect(lambda: send("load:" + self.files.currentText()))
        self.list_files()
        self.refresh()

    def services(self, flags):
        self.available = flags
        if flags:
            self.expiry.start(2000)
        if not flags and self.busy:
            self.result("Verbindung zum Kartendienst unterbrochen")
        self.refresh()

    def list_files(self):
        self.files.clear()
        self.files.addItems(list(map_files()))

    def result(self, text):
        self.busy = False
        self.message.setText(text)
        if text.startswith("Geladen"):
            self.remove(True)
        self.list_files()
        self.refresh()

    def choose(self, point):
        if not free(self.grid.grid, point) or len(self.grid.points) >= 32:
            self.message.setText("Nur freie Zellen wählen · maximal 32 Wegpunkte")
            return
        if not self.running and not self.busy:
            self.grid.points.append(point)
            self.message.setText("Ziel  %.2f / %.2f m  ·  Ab zwei Punkten unter Patrouille starten" % point)
            self.refresh()

    def remove(self, all_points):
        del self.grid.points[0 if all_points else -1:]
        self.refresh()

    def refresh(self):
        n = len(self.grid.points)
        idle = not self.running and not self.busy
        self.count.setText(f"{n} Wegpunkte" if n != 1 else "1 Wegpunkt")
        self.grid.update()
        self.stop.setEnabled(self.running)
        self.go.setEnabled(idle and n > 0 and not self.locked and self.grid.pose is not None)
        self.undo.setEnabled(idle and n > 0)
        self.clear.setEnabled(idle and n > 0)
        self.save.setEnabled(bool(self.available & 1) and idle and self.grid.grid is not None
                             and not self.locked)
        self.load.setEnabled(bool(self.available & 2) and idle and self.files.count() > 0
                             and not self.locked)
