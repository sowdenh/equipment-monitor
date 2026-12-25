"""The connection to the equipment.

Commands go over TCP, because each one must arrive and be answered. Readings
come over UDP, because a late reading is useless and a newer one is coming.
"""

from PySide6.QtCore import QElapsedTimer, QObject, QTimer, Signal
from PySide6.QtNetwork import QAbstractSocket, QHostAddress, QTcpSocket, QUdpSocket

import protocol
from protocol import Command, CommandRequest, MessageType, Reply, Result, Telemetry

REPLY_TIMEOUT_MS = 2000
CONNECT_TIMEOUT_MS = 3000
FIRST_RETRY_MS = 500
LONGEST_RETRY_MS = 5000

COMMAND_NAMES = {
    Command.START_TELEMETRY: "Start readings",
    Command.SELF_TEST: "Self-test",
    Command.SET_FAN: "Set fan power",
    Command.RESTART: "Restart",
}
RESULT_WORDS = {
    Result.BAD_VALUE: "refused, the value is not allowed",
    Result.UNKNOWN_COMMAND: "refused, the unit does not know this command",
}


class Link(QObject):
    connected = Signal()
    disconnected = Signal(str)  # why
    telemetry = Signal(int, object)  # sequence number, Telemetry
    damaged = Signal()
    command_done = Signal(int, bool, str)  # command, worked, what to tell the operator

    def __init__(self, host: str, port: int, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._address, self._port = QHostAddress(host), port
        if self._address.isNull():
            raise ValueError(f"{host!r} is not an IP address")
        self._stream = protocol.StreamDecoder()
        self._sequence = 0
        self._waiting: dict[int, tuple[int, int]] = {}  # sequence -> command, time sent
        self._clock = QElapsedTimer()
        self._clock.start()
        self._retry_ms = FIRST_RETRY_MS
        self._udp: QUdpSocket | None = None

        self._tcp = QTcpSocket(self)
        self._tcp.connected.connect(self._on_connected)
        self._tcp.readyRead.connect(self._on_commands_ready)
        self._tcp.stateChanged.connect(self._on_state)
        self._retry = QTimer(self, singleShot=True)
        self._retry.timeout.connect(self._connect)
        self._connect_limit = QTimer(self, singleShot=True, interval=CONNECT_TIMEOUT_MS)
        self._connect_limit.timeout.connect(self._tcp.abort)
        self._reply_check = QTimer(self, interval=250)
        self._reply_check.timeout.connect(self._expire_commands)

    @property
    def is_connected(self) -> bool:
        return self._tcp.state() == QAbstractSocket.SocketState.ConnectedState

    def start(self) -> None:
        self._reply_check.start()
        self._connect()

    def stop(self) -> None:
        for timer in (self._retry, self._connect_limit, self._reply_check):
            timer.stop()
        self._tcp.blockSignals(True)
        self._tcp.abort()
        self._tcp.blockSignals(False)
        self._close_udp()

    def send(self, command: Command, value: int = 0) -> bool:
        """Send a command. The answer arrives later, through command_done."""
        if not self.is_connected:
            self.command_done.emit(command, False, f"{COMMAND_NAMES[command]}: not connected")
            return False
        self._sequence = (self._sequence + 1) & 0xFFFF
        self._waiting[self._sequence] = (command, self._clock.elapsed())
        payload = CommandRequest(command, value).pack()
        self._tcp.write(protocol.encode(MessageType.COMMAND, self._sequence, payload))
        return True

    def _connect(self) -> None:
        self._connect_limit.start()
        self._tcp.connectToHost(self._address, self._port)

    def _on_connected(self) -> None:
        self._connect_limit.stop()
        self._retry_ms = FIRST_RETRY_MS
        self._stream = protocol.StreamDecoder()
        # A new port for each connection keeps old readings out of this one.
        self._close_udp()
        self._udp = QUdpSocket(self)
        self._udp.readyRead.connect(self._on_readings_ready)
        self._udp.bind(self._tcp.localAddress(), 0)
        self.connected.emit()
        self.send(Command.START_TELEMETRY, self._udp.localPort())

    def _on_state(self, state: QAbstractSocket.SocketState) -> None:
        if state != QAbstractSocket.SocketState.UnconnectedState:
            return
        self._connect_limit.stop()
        self._close_udp()
        waiting, self._waiting = self._waiting, {}
        for command, _ in waiting.values():
            self.command_done.emit(
                command, False, f"{COMMAND_NAMES[command]}: connection lost before the answer"
            )
        self.disconnected.emit(self._tcp.errorString())
        # Wait longer after each failure instead of hammering the equipment.
        self._retry.start(self._retry_ms)
        self._retry_ms = min(self._retry_ms * 2, LONGEST_RETRY_MS)

    def _close_udp(self) -> None:
        if self._udp is not None:
            self._udp.close()
            self._udp.deleteLater()
            self._udp = None

    def _on_readings_ready(self) -> None:
        udp = self._udp
        while udp is not None and udp is self._udp and udp.hasPendingDatagrams():
            datagram = udp.receiveDatagram()
            if not datagram.senderAddress().isEqual(self._tcp.peerAddress()):
                continue
            try:
                message = protocol.decode(datagram.data().data())
                if message.type != MessageType.TELEMETRY:
                    continue
                reading = Telemetry.unpack(message.payload)
            except protocol.ProtocolError:
                self.damaged.emit()
                continue
            self.telemetry.emit(message.sequence, reading)

    def _on_commands_ready(self) -> None:
        for message in self._stream.feed(self._tcp.readAll().data()):
            if message.type != MessageType.REPLY:
                continue
            try:
                self._on_reply(Reply.unpack(message.payload))
            except protocol.ProtocolError:
                continue

    def _on_reply(self, reply: Reply) -> None:
        # Match on the sequence number. An answer that comes after its time
        # limit must not be taken for the answer to a newer command.
        if self._waiting.get(reply.replying_to, (None,))[0] != reply.command:
            return
        command, _ = self._waiting.pop(reply.replying_to)
        name = COMMAND_NAMES[command]
        if reply.result != Result.OK:
            words = RESULT_WORDS.get(reply.result, f"failed with code {reply.result}")
            self.command_done.emit(command, False, f"{name}: {words}")
        elif command == Command.SELF_TEST:
            failed = [part for bit, part in protocol.SELF_TEST_PARTS.items() if reply.failed_parts & bit]
            unknown = reply.failed_parts & ~sum(protocol.SELF_TEST_PARTS)
            if unknown:
                failed.append(f"unknown part (code {unknown})")
            text = f"found a problem: {', '.join(failed)}" if failed else "no problems found"
            self.command_done.emit(command, True, f"{name}: {text}")
        else:
            self.command_done.emit(command, True, f"{name}: done")

    def _expire_commands(self) -> None:
        now = self._clock.elapsed()
        late = [s for s, (_, sent) in self._waiting.items() if now - sent >= REPLY_TIMEOUT_MS]
        for sequence in late:
            command, _ = self._waiting.pop(sequence)
            self.command_done.emit(
                command, False, f"{COMMAND_NAMES[command]}: no answer within 2 seconds"
            )
