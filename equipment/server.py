"""Puts the sensor unit on the network: commands over TCP, readings over UDP."""

import random

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QHostAddress, QTcpServer, QTcpSocket, QUdpSocket

import protocol
from equipment.unit import SensorUnit
from protocol import Command, CommandRequest, MessageType, Reply, Result

SEND_EVERY_MS = 200


class EquipmentServer(QObject):
    """Serves one monitor at a time. A new connection replaces the old one."""

    restarted = Signal()

    def __init__(self, unit: SensorUnit, port: int = 0, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.unit = unit
        self._random = random.Random(1)
        self._client: QTcpSocket | None = None
        self._stream = protocol.StreamDecoder()
        self._telemetry_port = 0
        # Replies and readings are numbered separately. Otherwise every reply
        # would leave a gap in the readings, and look like a lost message.
        self._reply_sequence = 0
        self._telemetry_sequence = 0
        self._udp = QUdpSocket(self)
        self._server = QTcpServer(self)
        self._server.newConnection.connect(self._accept)
        # Only programs on this computer can connect.
        if not self._server.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHost), port):
            raise OSError(f"cannot listen on port {port}: {self._server.errorString()}")
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(SEND_EVERY_MS)

    @property
    def port(self) -> int:
        return self._server.serverPort()

    def close(self) -> None:
        self._timer.stop()
        self._server.close()
        self._drop_client()

    def _accept(self) -> None:
        while (client := self._server.nextPendingConnection()) is not None:
            self._drop_client()
            self._client = client
            self._stream = protocol.StreamDecoder()
            client.readyRead.connect(self._read)
            client.disconnected.connect(self._client_left)
            self._read()

    def _drop_client(self) -> None:
        client, self._client = self._client, None
        self._telemetry_port = 0
        if client is not None:
            client.readyRead.disconnect(self._read)
            client.disconnected.disconnect(self._client_left)
            client.disconnected.connect(client.deleteLater)
            client.disconnectFromHost()  # sends what is waiting, then closes

    def _client_left(self) -> None:
        client, self._client = self._client, None
        self._telemetry_port = 0
        client.deleteLater()

    def _read(self) -> None:
        client = self._client
        for message in self._stream.feed(client.readAll().data()):
            if message.type != MessageType.COMMAND:
                continue
            try:
                request = CommandRequest.unpack(message.payload)
            except protocol.ProtocolError:
                continue
            self._handle(client, request, message.sequence)
            if client is not self._client:
                return  # the command restarted the unit

    def _handle(self, client: QTcpSocket, request: CommandRequest, sequence: int) -> None:
        if request.command == Command.START_TELEMETRY:
            result = Result.OK if request.value else Result.BAD_VALUE
            if request.value:
                self._telemetry_port = request.value
            reply = Reply(sequence, request.command, result)
        elif request.command == Command.RESTART:
            reply = Reply(sequence, request.command, Result.OK)
        else:
            reply = self.unit.handle(request, sequence)
        self._reply_sequence = (self._reply_sequence + 1) & 0xFFFF
        client.write(protocol.encode(MessageType.REPLY, self._reply_sequence, reply.pack()))
        if request.command == Command.RESTART:
            # A real restart drops the connection, so this one does too.
            self.unit.faults.frozen = False
            self.unit.restart()
            self._drop_client()
            self.restarted.emit()

    def _tick(self) -> None:
        self.unit.step(SEND_EVERY_MS / 1000)
        faults = self.unit.faults
        if not self._telemetry_port or faults.silent:
            return
        self._telemetry_sequence = (self._telemetry_sequence + 1) & 0xFFFF
        data = protocol.encode(
            MessageType.TELEMETRY, self._telemetry_sequence, self.unit.reading.pack()
        )
        if faults.lose_messages and self._random.random() < 0.4:
            return
        if faults.damage_messages and self._random.random() < 0.4:
            data = bytearray(data)
            data[self._random.randrange(len(data))] ^= 0x10
            data = bytes(data)
        self._udp.writeDatagram(
            data, QHostAddress(QHostAddress.SpecialAddress.LocalHost), self._telemetry_port
        )
