"""The messages the equipment and the monitor exchange.

docs/message-format.md describes every byte. Nothing here opens a socket or a
window, so it can be tested on its own.
"""

import struct
import zlib
from dataclasses import dataclass
from enum import IntEnum

MAGIC = b"EM"
VERSION = 1
HEADER = struct.Struct(">2sBBHH")  # magic, version, type, sequence, payload length
CHECKSUM = struct.Struct(">I")
MAX_PAYLOAD = 64

TELEMETRY_BODY = struct.Struct(">IhHHBh")
COMMAND_BODY = struct.Struct(">BH")
REPLY_BODY = struct.Struct(">HBBB")


class ProtocolError(ValueError):
    """The bytes are not a message this program can use."""


class DamagedMessage(ProtocolError):
    """The checksum does not match, so the bytes changed on the way."""


class MessageType(IntEnum):
    TELEMETRY = 1
    COMMAND = 2
    REPLY = 3


class Command(IntEnum):
    START_TELEMETRY = 1  # value: the UDP port to send readings to
    SELF_TEST = 2  # value: 0
    SET_FAN = 3  # value: fan power, 0 to 100 percent
    RESTART = 4  # value: 0


class Result(IntEnum):
    OK = 0
    BAD_VALUE = 1
    UNKNOWN_COMMAND = 2


# Bits in a self-test reply. A set bit means that part failed.
FAN_FAILED = 1
SUPPLY_FAILED = 2
RECEIVER_FAILED = 4
SELF_TEST_PARTS = {
    FAN_FAILED: "fan",
    SUPPLY_FAILED: "power supply",
    RECEIVER_FAILED: "receiver",
}


@dataclass(frozen=True)
class Message:
    type: int
    sequence: int
    payload: bytes


@dataclass(frozen=True)
class Telemetry:
    uptime_ms: int
    temperature_c: float
    supply_v: float
    fan_rpm: int
    fan_power: int  # percent the fan was told to run at
    signal_dbm: float

    def pack(self) -> bytes:
        return TELEMETRY_BODY.pack(
            self.uptime_ms,
            round(self.temperature_c * 10),
            round(self.supply_v * 1000),
            self.fan_rpm,
            self.fan_power,
            round(self.signal_dbm * 10),
        )

    @classmethod
    def unpack(cls, payload: bytes) -> "Telemetry":
        uptime, temperature, supply, rpm, power, signal = _unpack(TELEMETRY_BODY, payload)
        return cls(uptime, temperature / 10, supply / 1000, rpm, power, signal / 10)


@dataclass(frozen=True)
class CommandRequest:
    command: int
    value: int = 0

    def pack(self) -> bytes:
        return COMMAND_BODY.pack(self.command, self.value)

    @classmethod
    def unpack(cls, payload: bytes) -> "CommandRequest":
        return cls(*_unpack(COMMAND_BODY, payload))


@dataclass(frozen=True)
class Reply:
    replying_to: int  # the sequence number of the command being answered
    command: int
    result: int
    failed_parts: int = 0

    def pack(self) -> bytes:
        return REPLY_BODY.pack(self.replying_to, self.command, self.result, self.failed_parts)

    @classmethod
    def unpack(cls, payload: bytes) -> "Reply":
        return cls(*_unpack(REPLY_BODY, payload))


def _unpack(body: struct.Struct, payload: bytes) -> tuple:
    if len(payload) != body.size:
        raise ProtocolError(f"expected {body.size} bytes of payload, got {len(payload)}")
    return body.unpack(payload)


def encode(message_type: int, sequence: int, payload: bytes) -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ProtocolError(f"payload is {len(payload)} bytes, the limit is {MAX_PAYLOAD}")
    start = HEADER.pack(MAGIC, VERSION, message_type, sequence & 0xFFFF, len(payload)) + payload
    return start + CHECKSUM.pack(zlib.crc32(start))


def _payload_length(data: bytes) -> int:
    """Check a header and return how long its payload claims to be."""
    magic, version, _, _, length = HEADER.unpack_from(data)
    if magic != MAGIC:
        raise ProtocolError("does not start with the letters EM")
    if version != VERSION:
        raise ProtocolError(f"uses format version {version}, this program knows {VERSION}")
    if length > MAX_PAYLOAD:
        raise ProtocolError(f"claims a {length}-byte payload, the limit is {MAX_PAYLOAD}")
    return length


def decode(data: bytes) -> Message:
    """Read exactly one message, such as one UDP datagram."""
    if len(data) < HEADER.size + CHECKSUM.size:
        raise ProtocolError(f"only {len(data)} bytes long")
    # Check the checksum first. After damage, no other field can be believed.
    body, checksum = data[: -CHECKSUM.size], data[-CHECKSUM.size :]
    if zlib.crc32(body) != CHECKSUM.unpack(checksum)[0]:
        raise DamagedMessage("checksum does not match")
    if _payload_length(body) != len(body) - HEADER.size:
        raise ProtocolError("payload length does not match the message")
    _, _, message_type, sequence, _ = HEADER.unpack_from(body)
    return Message(message_type, sequence, body[HEADER.size :])


class StreamDecoder:
    """Finds messages in TCP data.

    TCP delivers a stream of bytes, not messages. One read can hold half a
    message or three and a half, so leftover bytes wait here for the rest.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()
        self.skipped_bytes = 0

    def feed(self, data: bytes) -> list[Message]:
        self._buffer += data
        messages = []
        while len(self._buffer) >= HEADER.size:
            try:
                size = HEADER.size + _payload_length(self._buffer) + CHECKSUM.size
                if len(self._buffer) < size:
                    break
                messages.append(decode(bytes(self._buffer[:size])))
                del self._buffer[:size]
            except ProtocolError:
                self._skip_to_next_start()
        return messages

    def _skip_to_next_start(self) -> None:
        """After bad bytes, look for the next place a message could begin."""
        start = self._buffer.find(MAGIC, 1)
        if start == -1:
            # The last byte may be the first half of the next "EM".
            start = len(self._buffer) - (self._buffer[-1:] == MAGIC[:1])
        self.skipped_bytes += start
        del self._buffer[:start]
