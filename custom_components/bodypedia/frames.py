"""BodyPedia SDK message layouts. Wire validation on hardware is pending."""

from dataclasses import dataclass
from functools import reduce
from operator import xor
from secrets import token_bytes
from struct import Struct

_WEIGHT = Struct(">BBbiiib")


def handshake() -> bytes:
    """Start a session using the Android SDK's initial request format."""
    message = bytes.fromhex("AA 09 01") + token_bytes(3)
    frame = message + bytes([reduce(xor, message), 0x55])
    return bytes(value ^ 0xB7 for value in frame)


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
