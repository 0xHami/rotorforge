"""SBUS and CRSF RC frame packing for the fibre AI ground station (docs/SERVICE.md SIT-008).

* SBUS: 25 bytes — header 0x0F, 22 bytes carrying 16 channels of 11 bits (LSB first), a flags byte
  (bit 0 ch17, bit 1 ch18, bit 2 frame lost, bit 3 failsafe), footer 0x00. Serial 100000 baud 8E2, inverted.
* CRSF: RC_CHANNELS_PACKED frame — [destination, length, type 0x16, 22 payload bytes (16 x 11 bits), CRC8 DVB-S2
  over type and payload]. Serial 420000 baud 8N1.

Both use the same 11-bit channel scale: 172 .. 1811 ticks for 988 .. 2012 us, mid 992 = 1500 us
(``us = ticks * 5 / 8 + 880``). ``InputBridge`` converts microsecond channel values from the station into frames
and writes them to a transport (a serial port, or ``RecordingTransport`` in tests).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

SBUS_HEADER = 0x0F
SBUS_FOOTER = 0x00
SBUS_FLAG_CH17 = 0x01
SBUS_FLAG_CH18 = 0x02
SBUS_FLAG_FRAME_LOST = 0x04
SBUS_FLAG_FAILSAFE = 0x08
SBUS_FRAME_LEN = 25

CRSF_ADDRESS_FLIGHT_CONTROLLER = 0xC8
CRSF_ADDRESS_RADIO_TRANSMITTER = 0xEA
CRSF_FRAMETYPE_RC_CHANNELS_PACKED = 0x16
CRSF_RC_PAYLOAD_LEN = 22

TICKS_MIN, TICKS_MID, TICKS_MAX = 172, 992, 1811
CHANNELS = 16


def us_to_ticks(us: float) -> int:
    """Microseconds -> 11-bit channel ticks (1500 us -> 992), clamped to 0..2047."""
    return max(0, min(2047, round((us - 880.0) * 8.0 / 5.0)))


def ticks_to_us(ticks: int) -> float:
    """11-bit channel ticks -> microseconds (992 -> 1500)."""
    return ticks * 5.0 / 8.0 + 880.0


def _pack_11bit(channels: Sequence[int]) -> bytes:
    if len(channels) != CHANNELS:
        raise ValueError(f"need {CHANNELS} channels, got {len(channels)}")
    bits = 0
    for i, ch in enumerate(channels):
        if not 0 <= ch <= 2047:
            raise ValueError(f"channel {i + 1} value {ch} outside 0..2047")
        bits |= (ch & 0x7FF) << (11 * i)
    return bits.to_bytes(22, "little")


def _unpack_11bit(payload: bytes) -> list[int]:
    if len(payload) != 22:
        raise ValueError(f"need 22 payload bytes, got {len(payload)}")
    bits = int.from_bytes(payload, "little")
    return [(bits >> (11 * i)) & 0x7FF for i in range(CHANNELS)]


# --- SBUS ----------------------------------------------------------------------------------------------
def pack_sbus(channels: Sequence[int], flags: int = 0) -> bytes:
    """16 channel tick values (+ flag bits) -> one 25-byte SBUS frame."""
    if not 0 <= flags <= 0x0F:
        raise ValueError("SBUS flags use bits 0..3 only")
    return bytes([SBUS_HEADER]) + _pack_11bit(channels) + bytes([flags, SBUS_FOOTER])


def unpack_sbus(frame: bytes) -> tuple[list[int], int]:
    """One SBUS frame -> (16 channel ticks, flags). Raises ValueError on a malformed frame."""
    if len(frame) != SBUS_FRAME_LEN:
        raise ValueError(f"SBUS frame is {SBUS_FRAME_LEN} bytes, got {len(frame)}")
    if frame[0] != SBUS_HEADER:
        raise ValueError(f"bad SBUS header 0x{frame[0]:02X}")
    if frame[24] != SBUS_FOOTER:
        raise ValueError(f"bad SBUS footer 0x{frame[24]:02X}")
    return _unpack_11bit(frame[1:23]), frame[23]


# --- CRSF ----------------------------------------------------------------------------------------------
def crc8_dvb_s2(data: bytes, crc: int = 0) -> int:
    """CRC-8 with polynomial 0xD5 (DVB-S2), as CRSF uses over type + payload."""
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0xD5) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def pack_crsf_rc(channels: Sequence[int], destination: int = CRSF_ADDRESS_FLIGHT_CONTROLLER) -> bytes:
    """16 channel ticks -> one CRSF RC_CHANNELS_PACKED frame (26 bytes)."""
    payload = _pack_11bit(channels)
    body = bytes([CRSF_FRAMETYPE_RC_CHANNELS_PACKED]) + payload
    return bytes([destination, len(body) + 1]) + body + bytes([crc8_dvb_s2(body)])


def unpack_crsf_rc(frame: bytes) -> list[int]:
    """One CRSF RC_CHANNELS_PACKED frame -> 16 channel ticks. Raises ValueError on length, type or CRC errors."""
    if len(frame) < 4:
        raise ValueError("CRSF frame too short")
    length = frame[1]
    if len(frame) != length + 2:
        raise ValueError(f"CRSF length byte {length} does not match frame of {len(frame)} bytes")
    if frame[2] != CRSF_FRAMETYPE_RC_CHANNELS_PACKED:
        raise ValueError(f"not an RC_CHANNELS_PACKED frame (type 0x{frame[2]:02X})")
    body, crc = frame[2:-1], frame[-1]
    if crc8_dvb_s2(body) != crc:
        raise ValueError("CRSF CRC mismatch")
    return _unpack_11bit(body[1:])


# --- bridge ----------------------------------------------------------------------------------------------
class Transport(Protocol):
    def write(self, data: bytes) -> Any: ...


@dataclass
class RecordingTransport:
    """Keeps every frame written; the test double for a serial port."""

    frames: list[bytes] = field(default_factory=list)

    def write(self, data: bytes) -> int:
        self.frames.append(bytes(data))
        return len(data)


class SerialTransport:
    """pyserial port opened lazily with the protocol's line settings (SBUS 100000 8E2 — needs an inverter on most USB adapters; CRSF 420000 8N1)."""

    def __init__(self, port: str, protocol: str) -> None:
        self.port = port
        self.protocol = protocol
        self._ser: Any = None

    def open(self) -> None:
        try:
            import serial  # type: ignore[import-not-found]
        except Exception as exc:
            raise RuntimeError(f"pyserial not importable: {exc}") from exc
        if self.protocol == "sbus":
            self._ser = serial.Serial(self.port, baudrate=100000, bytesize=8, parity=serial.PARITY_EVEN, stopbits=2)
        else:
            self._ser = serial.Serial(self.port, baudrate=420000, bytesize=8, parity=serial.PARITY_NONE, stopbits=1)

    def write(self, data: bytes) -> int:
        if self._ser is None:
            self.open()
        return int(self._ser.write(data))


class InputBridge:
    """Turns microsecond channel values into SBUS or CRSF frames and writes them to the transport.

    ``send(channels_us)`` pads to 16 channels with ``default_us`` (1500; throttle channel 3 gets ``throttle_default_us``
    = 1000 when absent), returns the frame it wrote. ``failsafe`` marks the SBUS flags byte (CRSF has no such flag:
    the station stops sending instead, which is what a receiver treats as failsafe).
    """

    def __init__(self, transport: Transport, protocol: str = "crsf", default_us: int = 1500, throttle_default_us: int = 1000) -> None:
        if protocol not in ("sbus", "crsf"):
            raise ValueError("protocol must be 'sbus' or 'crsf'")
        self.transport = transport
        self.protocol = protocol
        self.default_us = default_us
        self.throttle_default_us = throttle_default_us
        self.frames_sent = 0

    def channels_ticks(self, channels_us: Sequence[float]) -> list[int]:
        full = [self.default_us] * CHANNELS
        full[2] = self.throttle_default_us
        for i, us in enumerate(channels_us[:CHANNELS]):
            full[i] = us
        return [us_to_ticks(us) for us in full]

    def frame(self, channels_us: Sequence[float], failsafe: bool = False) -> bytes:
        ticks = self.channels_ticks(channels_us)
        if self.protocol == "sbus":
            return pack_sbus(ticks, SBUS_FLAG_FAILSAFE | SBUS_FLAG_FRAME_LOST if failsafe else 0)
        return pack_crsf_rc(ticks)

    def send(self, channels_us: Sequence[float], failsafe: bool = False) -> bytes:
        data = self.frame(channels_us, failsafe)
        self.transport.write(data)
        self.frames_sent += 1
        return data
