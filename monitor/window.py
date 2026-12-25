"""The operator's screen. It shows what the controller knows and decides nothing."""

from collections import deque
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from monitor.controller import Controller
from monitor.health import FULL_SPEED_RPM, Check, Event, Status
from protocol import Command, Telemetry

INK, QUIET_INK, LINE_BLUE = "#191919", "#666666", "#257de0"
GRID, EDGE, PAGE = "#e7e7e7", "#c2c2c2", "#f9f9f9"
# Every state has a symbol and a word, because colour alone is easy to miss.
LOOKS = {
    Status.GOOD: ("✓", "Good", "#0aac23"),
    Status.WARNING: ("▲", "Warning", "#fbb315"),
    Status.FAULT: ("✖", "Fault", "#dc3c3d"),
    Status.NO_DATA: ("?", "Unknown", "#8a8a8a"),
}
TREND_POINTS = 300  # one minute at five readings a second
LOG_ROWS = 500


class Trend(QWidget):
    """A small line of the last minute, with the warning limit dashed."""

    def __init__(self, low: float, high: float, limit: float | None) -> None:
        super().__init__()
        self._low, self._high, self._limit = low, high, limit
        self._values: deque[float | None] = deque(maxlen=TREND_POINTS)
        self.setMinimumHeight(56)

    def add(self, value: float | None) -> None:
        """Add a value. None leaves a gap, so missing data never looks real."""
        if value is None and (not self._values or self._values[-1] is None):
            return
        self._values.append(value)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(1, 3, -5, -3)

        def place(index: int, value: float) -> QPointF:
            share = (min(max(value, self._low), self._high) - self._low) / (self._high - self._low)
            x = area.right() - (len(self._values) - 1 - index) * area.width() / (TREND_POINTS - 1)
            return QPointF(x, area.bottom() - share * area.height())

        painter.setPen(QPen(QColor(GRID), 1))
        painter.drawLine(area.bottomLeft(), area.bottomRight())
        if self._limit is not None:
            painter.setPen(QPen(QColor(EDGE), 1, Qt.PenStyle.DashLine))
            y = place(0, self._limit).y()
            painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
        painter.setPen(QPen(QColor(LINE_BLUE), 2))
        run = []
        for index, value in enumerate([*self._values, None]):
            if value is not None:
                run.append(place(index, value))
            elif run:
                painter.drawPolyline(QPolygonF(run))
                run = []
        if self._values and self._values[-1] is not None:
            painter.setBrush(QColor(LINE_BLUE))
            painter.drawEllipse(place(len(self._values) - 1, self._values[-1]), 2.5, 2.5)


class Tile(QFrame):
    """One reading: its name, state, value, limits and trend."""

    def __init__(self, name: str, limits: str, trend: Trend) -> None:
        super().__init__(objectName="card")
        self.state = QLabel()
        self.value = QLabel("–", objectName="value")
        self.trend = trend
        top = QHBoxLayout()
        top.addWidget(QLabel(name, objectName="heading"))
        top.addStretch()
        top.addWidget(self.state)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.value)
        layout.addWidget(trend)
        layout.addWidget(QLabel(limits, objectName="quiet"))

    def show_reading(self, text: str, status: Status) -> None:
        self.value.setText(text)
        self.value.setStyleSheet(f"color: {QUIET_INK if status == Status.NO_DATA else INK}")
        symbol, word, colour = LOOKS[status]
        self.state.setText(f'<span style="color:{colour}">{symbol}</span> {word}')


class MonitorWindow(QMainWindow):
    def __init__(self, controller: Controller, where: str) -> None:
        super().__init__()
        self.controller = controller
        self.setWindowTitle("Equipment monitor")
        self.resize(1040, 760)
        self.setStyleSheet(
            f"QWidget {{ color: {INK}; font-size: 13px; }}"
            f"QMainWindow, #page {{ background: {PAGE}; }}"
            f"#card {{ background: white; border: 1px solid {GRID}; border-radius: 6px; }}"
            f"#heading {{ font-weight: 600; }}"
            f"#quiet {{ color: {QUIET_INK}; }}"
            f"#value {{ font-size: 26px; font-weight: 600; }}"
            f"QPushButton {{ background: white; border: 1px solid {EDGE}; border-radius: 4px;"
            f" padding: 6px 14px; }}"
            f"QPushButton:hover, QPushButton:focus {{ border-color: {LINE_BLUE}; }}"
            f"QPushButton:disabled {{ color: {EDGE}; }}"
            f"QTableWidget {{ background: white; border: none; }}"
            f"QHeaderView::section {{ background: white; border: none; padding: 4px;"
            f" color: {QUIET_INK}; }}"
        )

        self.banner = QLabel()
        self.link_text = QLabel(objectName="quiet")
        top = QHBoxLayout()
        top.addWidget(self.banner)
        top.addStretch()
        top.addWidget(self.link_text)

        self.temperature = Tile("Temperature", "Warning at 60 °C, fault at 75 °C", Trend(20, 90, 60))
        self.supply = Tile("Supply voltage", "Warning at 22 V, fault at 20 V", Trend(16, 26, 22))
        self.fan = Tile("Fan speed", "Warning below 60% of the set speed", Trend(0, FULL_SPEED_RPM, None))
        self.signal = Tile("Signal", "Warning at −85 dBm, fault at −105 dBm", Trend(-110, -40, -85))
        self.tiles = (self.temperature, self.supply, self.fan, self.signal)
        tiles = QGridLayout()
        for column, tile in enumerate(self.tiles):
            tiles.addWidget(tile, 0, column)
            tiles.setColumnStretch(column, 1)

        self.diagnosis = QLabel(wordWrap=True, textFormat=Qt.TextFormat.RichText)
        self.diagnosis.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.diagnosis.setMinimumHeight(54)
        diagnosis_card = _card("Likely cause and what to check", self.diagnosis)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Time", "State", "Event"])
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setShowGrid(False)

        page = QWidget(objectName="page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.setSpacing(12)
        layout.addLayout(top)
        layout.addLayout(tiles)
        layout.addWidget(diagnosis_card)
        layout.addWidget(self._controls())
        layout.addWidget(_card("Event log, newest first", self.table), 1)
        self.setCentralWidget(page)

        self._where = where
        controller.changed.connect(self.refresh)
        controller.reading.connect(self._add_to_trends)
        controller.session_started.connect(self._break_trends)
        controller.logged.connect(self._add_event)
        self.refresh()

    def _controls(self) -> QWidget:
        self.self_test = QPushButton("Run self-test")
        self.self_test.clicked.connect(lambda: self.controller.link.send(Command.SELF_TEST))
        self.restart = QPushButton("Restart unit…")
        self.restart.clicked.connect(self._confirm_restart)
        self.fan_slider = QSlider(Qt.Orientation.Horizontal)
        self.fan_slider.setRange(0, 100)
        self.fan_slider.setValue(60)
        self.fan_slider.setAccessibleName("Fan power")
        self.fan_label = QLabel("60%")
        self.fan_label.setMinimumWidth(40)
        self.fan_slider.valueChanged.connect(lambda v: self.fan_label.setText(f"{v}%"))
        self.set_fan = QPushButton("Set fan power")
        self.set_fan.clicked.connect(
            lambda: self.controller.link.send(Command.SET_FAN, self.fan_slider.value())
        )
        self.buttons = (self.self_test, self.restart, self.set_fan)
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.self_test)
        layout.addWidget(self.restart)
        layout.addSpacing(24)
        layout.addWidget(self.fan_slider, 1)
        layout.addWidget(self.fan_label)
        layout.addWidget(self.set_fan)
        return row

    def _confirm_restart(self) -> None:
        answer = QMessageBox.question(
            self, "Restart the unit?", "Readings stop until the unit is back. Restart it now?"
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.controller.link.send(Command.RESTART)

    def refresh(self) -> None:
        controller, health = self.controller, self.controller.health
        status = controller.status
        symbol, word, colour = LOOKS[status]
        self.banner.setText(
            f'<span style="font-size:22px; font-weight:600">'
            f'<span style="color:{colour}">{symbol}</span> {word}</span>'
        )
        if controller.connected:
            self.link_text.setText(
                f"Connected to {self._where}  ·  {health.received} readings, "
                f"{health.lost} missed, {health.damaged} arrived damaged"
            )
        else:
            self.link_text.setText(f"Not connected to {self._where}, trying again")
        for button in self.buttons:
            button.setEnabled(controller.connected)
        self._show_readings(health.latest, status == Status.NO_DATA)
        causes = controller.diagnosis
        self.diagnosis.setText(
            "<br>".join(f"<b>{d.cause}.</b> {d.next_step}" for d in causes)
            if causes
            else "Nothing looks wrong."
        )

    def _show_readings(self, reading: Telemetry | None, stale: bool) -> None:
        if reading is None:
            for tile in self.tiles:
                tile.show_reading("–", Status.NO_DATA)
            return
        health = self.controller.health
        rows: list[tuple[Tile, str, Check]] = [
            (self.temperature, f"{reading.temperature_c:.1f} °C", health.temperature),
            (self.supply, f"{reading.supply_v:.1f} V", health.supply),
            (self.fan, f"{reading.fan_rpm} rpm", health.fan),
            (self.signal, f"{reading.signal_dbm:.0f} dBm".replace("-", "−"), health.signal),
        ]
        for tile, text, check in rows:
            # Say plainly that an old value is old.
            tile.show_reading(
                f"was {text}" if stale else text,
                Status.NO_DATA if stale else Status(check.level),
            )
        if stale:
            self._break_trends()

    def _add_to_trends(self, reading: Telemetry) -> None:
        if self.controller.health.frozen:
            return
        self.temperature.trend.add(reading.temperature_c)
        self.supply.trend.add(reading.supply_v)
        self.fan.trend.add(reading.fan_rpm)
        self.signal.trend.add(reading.signal_dbm)

    def _break_trends(self) -> None:
        for tile in self.tiles:
            tile.trend.add(None)

    def _add_event(self, time: datetime, event: Event) -> None:
        symbol, word, _ = LOOKS[event.level]
        self.table.insertRow(0)
        state = QTableWidgetItem(f"{symbol} {word}")
        for column, item in enumerate(
            (QTableWidgetItem(time.strftime("%H:%M:%S")), state, QTableWidgetItem(event.text))
        ):
            self.table.setItem(0, column, item)
        if self.table.rowCount() > LOG_ROWS:
            self.table.removeRow(LOG_ROWS)

    def closeEvent(self, event) -> None:
        self.controller.stop()
        super().closeEvent(event)


def _card(title: str, content: QWidget) -> QFrame:
    card = QFrame(objectName="card")
    layout = QVBoxLayout(card)
    layout.addWidget(QLabel(title, objectName="heading"))
    layout.addWidget(content)
    return card
