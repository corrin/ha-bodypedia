"""Application frames for the BodyPedia Android SDK's BLE transport."""

from dataclasses import dataclass
from datetime import datetime
from functools import reduce
from operator import xor
from secrets import token_bytes
from struct import Struct

_WEIGHT = Struct(">BBbiiib")


def valid_frame(frame: bytes) -> bool:
    return (
        len(frame) >= 4
        and frame[0] == 0xAA
        and frame[-1] == 0x55
        and reduce(xor, frame[:-2]) == frame[-2]
    )


def is_reply(frame: bytes, serial: bytes) -> bool:
    return (
        len(frame) == 10
        and frame[1:5] == serial
        and frame[5:7] == b"\xaa\xbb"
        and valid_frame(frame)
    )


def _request(header: bytes, nonce: bytes, mask: int) -> bytes:
    message = header + nonce
    frame = message + bytes([reduce(xor, message), 0x55])
    return bytes(value ^ mask for value in frame)


@dataclass(frozen=True)
class Requests:
    """The three random bytes are shared by all commands in one connection."""

    nonce: bytes

    def __post_init__(self):
        if len(self.nonce) != 3:
            raise ValueError("Expected a three-byte session identifier")

    def hello(self):
        return _request(bytes.fromhex("AA 09 01"), self.nonce, 0xB7)

    def live(self):
        return self._control(9, 2, self.nonce)

    def _control(self, kind, op, values):
        selector = (self.nonce[0] & 0xF0) | (self.nonce[2] & 0x0F)
        return _request(bytes([170, kind, op]), values, 0xB7 ^ selector)

    def clock(self, local: datetime):
        if not 2000 <= local.year <= 2099:
            raise ValueError("Scale supports years 2000 through 2099")
        return (
            self._control(8, 1, bytes([local.year - 2000, local.month, local.day])),
            self._control(8, 2, bytes([local.hour, local.minute, local.second])),
        )

    def setup(self):
        return _request(bytes.fromhex("aa0602"), bytes([0, 1, 0]), 0xA5)

    def leave_live(self):
        return _request(bytes.fromhex("aa0903"), self.nonce, 0xB7)

    def history(self, index: int):
        if not 0 <= index < 100:
            raise ValueError("Record index outside the documented 100-record capacity")
        return self._control(9, 4, bytes([index, 0, 0]))

    def body(self):
        return _request(bytes.fromhex("aa0502"), self.nonce, 0xA5)

    def body_parameter(self, percent=0):
        if type(percent) is not int or not 0 <= percent <= 100:
            raise ValueError("Expected integer scan progress from 0 to 100")
        return _request(
            bytes.fromhex("aa0603"), bytes([percent, 47 if percent else 35, 0]), 0xA5
        )

    def unit(self, code: int):
        if code not in (1, 2):
            raise ValueError("Expected SDK unit code 1 or 2")
        return _request(bytes.fromhex("aa0701"), bytes([1, code, 1]), 0xA5)

    def history_stream(self):
        return LiveFrames(size=50, mask=self.history(0)[0] ^ 0xAA)

    def weigh(self):
        return _request(bytes.fromhex("AA 01 00"), self.nonce, 0xA5)


def handshake() -> bytes:
    return Requests(token_bytes(3)).hello()


class LiveFrames:
    """Reassemble the 30-byte live stream across BLE notification boundaries."""

    def __init__(self, *, size=30, mask=0xA5):
        if size not in (30, 50):
            raise ValueError("Unsupported frame length")
        self.size = size
        self.mask = mask
        self.pending = bytearray()
        self.discarded = 0

    def feed(self, packet: bytes):
        self.pending.extend(value ^ self.mask for value in packet)
        frames = []
        while len(self.pending) >= self.size:
            frame = bytes(self.pending[: self.size])
            if valid_frame(frame):
                frames.append(frame)
                del self.pending[: self.size]
            else:
                del self.pending[0]
                self.discarded += 1
        return frames


@dataclass(frozen=True)
class Weight:
    mode: int
    state: int
    wave_filtering: int
    weight: float
    stable_weight: float
    net_weight_state: int


def parse_weight_fields(message: bytes) -> Weight:
    """Read fields from a complete, already decoded SDK message."""
    if len(message) < _WEIGHT.size or message[:2] not in (b"\xaa\x01", b"\xaa\x02"):
        raise ValueError("Expected a decoded weight message")
    _, mode, state, wave, live, stable, net = _WEIGHT.unpack_from(message)
    return Weight(mode, state, wave, live / 10, stable / 10, net)
