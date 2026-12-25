import json
import random
import zlib
from pathlib import Path

import pytest

import protocol
from protocol import (
    Command, CommandRequest, DamagedMessage, MessageType, ProtocolError, Reply, StreamDecoder, Telemetry,
)  # fmt: skip

READING = Telemetry(123456, 48.5, 24.012, 3010, 60, -61.5)
PACKET = protocol.encode(MessageType.TELEMETRY, 7, READING.pack())
EXAMPLES = json.loads((Path(__file__).parent.parent / "docs/example-messages.json").read_text())


def test_a_reading_survives_the_trip():
    message = protocol.decode(PACKET)
    assert (message.type, message.sequence) == (MessageType.TELEMETRY, 7)
    assert Telemetry.unpack(message.payload) == READING


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e["name"])
def test_documented_bytes_match_the_code(example):
    """The document gives exact bytes, so an encoder and decoder that share a
    mistake can't agree with each other and pass."""
    body = {1: Telemetry, 2: CommandRequest, 3: Reply}[example["type"]](**example["fields"])
    data = bytes.fromhex(example["bytes"])
    assert protocol.encode(example["type"], example["sequence"], body.pack()) == data
    assert type(body).unpack(protocol.decode(data).payload) == body


def test_every_single_bit_flip_is_caught():
    for bit in range(len(PACKET) * 8):
        damaged = bytearray(PACKET)
        damaged[bit // 8] ^= 1 << bit % 8
        with pytest.raises(DamagedMessage):
            protocol.decode(bytes(damaged))


@pytest.mark.parametrize("length", range(len(PACKET)))
def test_cut_off_messages_are_refused(length):
    with pytest.raises(ProtocolError):
        protocol.decode(PACKET[:length])


def test_other_versions_are_refused():
    body = bytearray(PACKET[:-4])
    body[2] = 2
    with pytest.raises(ProtocolError, match="version 2"):
        protocol.decode(bytes(body) + protocol.CHECKSUM.pack(zlib.crc32(body)))


def test_wrong_payload_size_is_refused():
    with pytest.raises(ProtocolError, match="payload"):
        Telemetry.unpack(b"123")


def commands(count):
    return [
        protocol.encode(MessageType.COMMAND, n, CommandRequest(Command.SET_FAN, n).pack())
        for n in range(count)
    ]


@pytest.mark.parametrize("size", [1, 2, 3, 7, 16, 17, 18, 1000])
def test_stream_split_anywhere_gives_the_same_messages(size):
    data = b"".join(commands(20))
    stream, found = StreamDecoder(), []
    for start in range(0, len(data), size):
        found += stream.feed(data[start : start + size])
    assert [m.sequence for m in found] == list(range(20))
    assert stream.skipped_bytes == 0


def test_stream_recovers_after_rubbish():
    first, second, third = commands(3)
    damaged = second[:9] + bytes([second[9] ^ 1]) + second[10:]
    stream = StreamDecoder()
    found = stream.feed(b"EEM\x00junkE" + first + damaged + third)
    assert [m.sequence for m in found] == [0, 2]


def test_stream_refuses_a_huge_claimed_length_at_once():
    stream = StreamDecoder()
    assert stream.feed(protocol.HEADER.pack(b"EM", 1, 2, 1, 65535)) == []
    assert [m.sequence for m in stream.feed(commands(1)[0])] == [0]


def test_random_bytes_never_crash_the_decoders():
    source = random.Random(4)
    stream = StreamDecoder()
    for _ in range(3000):
        data = source.choice([b"", b"EM\x01"]) + source.randbytes(source.randrange(80))
        stream.feed(data)
        assert len(stream._buffer) < 200
        with pytest.raises(ProtocolError):
            protocol.decode(data)
