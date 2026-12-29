"""Application frames for the BodyPedia Android SDK's BLE transport."""

from dataclasses import dataclass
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
        selector = (self.nonce[0] & 0xF0) | (self.nonce[2] & 0x0F)
        return _request(bytes.fromhex("AA 09 02"), self.nonce, 0xB7 ^ selector)

    def weigh(self):
        return _request(bytes.fromhex("AA 01 00"), self.nonce, 0xA5)


def handshake() -> bytes:
    return Requests(token_bytes(3)).hello()


class LiveFrames:
    """Reassemble the 30-byte live stream across BLE notification boundaries."""

    def __init__(self):
        self.pending = bytearray()
        self.discarded = 0

    def feed(self, packet: bytes):
        self.pending.extend(value ^ 0xA5 for value in packet)
        frames = []
        while len(self.pending) >= 30:
            frame = bytes(self.pending[:30])
            if valid_frame(frame):
                frames.append(frame)
                del self.pending[:30]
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
