# Message format, version 1

What the equipment and the monitor send each other. Either side could be
rewritten from this page alone. The unit is made up, and so is the format.

## Connections

| Used for | Transport | Who starts it |
| --- | --- | --- |
| Commands and replies | TCP | The monitor connects to the equipment |
| Readings, five a second | UDP | The equipment sends to the port named in *start telemetry* |

The equipment serves one monitor at a time. A new connection replaces the old one.
There is no login or encryption, so this format is not safe on a shared network.

## Every message

Numbers are big-endian (highest byte first).

| Byte | Size | Field |
| --- | --- | --- |
| 0 | 2 | The letters `EM` |
| 2 | 1 | Format version, 1 |
| 3 | 1 | Message type: 1 telemetry, 2 command, 3 reply |
| 4 | 2 | Sequence number. Goes up by one, and 65535 is followed by 0 |
| 6 | 2 | Payload length in bytes, at most 64 |
| 8 | varies | Payload |
| last 4 | 4 | CRC-32 of everything before it (the zlib kind) |

Telemetry, commands and replies are each numbered separately. A gap in the
telemetry numbers means that readings were lost.

## Telemetry payload, 13 bytes

| Byte | Type | Field | Unit |
| --- | --- | --- | --- |
| 0 | unsigned 32-bit | Time since the unit started | ms |
| 4 | signed 16-bit | Temperature | 0.1 °C |
| 6 | unsigned 16-bit | Supply voltage | mV |
| 8 | unsigned 16-bit | Fan speed | rpm |
| 10 | unsigned 8-bit | Fan power that was asked for | % |
| 11 | signed 16-bit | Signal strength | 0.1 dBm |

## Command payload, 3 bytes

An unsigned 8-bit command, then an unsigned 16-bit value.

| Command | Value | What it does |
| --- | --- | --- |
| 1 Start telemetry | UDP port, 1 to 65535 | Sends readings to that port |
| 2 Self-test | 0 | Checks the fan, power supply and receiver |
| 3 Set fan | 0 to 100 | Sets fan power in percent |
| 4 Restart | 0 | Replies, closes the connection, and starts again |

## Reply payload, 5 bytes

| Byte | Type | Field |
| --- | --- | --- |
| 0 | unsigned 16-bit | Sequence number of the command being answered |
| 2 | unsigned 8-bit | The command |
| 3 | unsigned 8-bit | 0 done, 1 value not allowed, 2 unknown command |
| 4 | unsigned 8-bit | Failed parts, for a self-test: 1 fan + 2 power supply + 4 receiver |

## Rules for the receiver

- Ignore a message whose checksum is wrong. No other field in it can be trusted.
- Refuse a version other than 1.
- On TCP, expect half messages and several at once. After bad bytes, look for the
  next `EM`.
- Ignore a telemetry message older than the newest one received.
- Treat a command with no reply within 2 seconds as failed.

## Example

A reading: 123.456 seconds after starting, 48.5 °C, 24.012 V, 3010 rpm at 60%
power, −61.5 dBm, sequence number 7.

```
45 4d 01 01 00 07 00 0d 00 01 e2 40 01 e5 5d cc 0b c2 3c fd 99 e5 dd 90 5c
```

[example-messages.json](example-messages.json) has more. The tests check the code
against those exact bytes.
