"""Discovery and session model for the observed Bluetooth profile."""

from dataclasses import dataclass
from functools import reduce
from operator import xor


@dataclass(frozen=True)
class Characteristic:
    uuid: str
    properties: tuple[str, ...]
    handle: int = 0


@dataclass(frozen=True)
class Service:
    uuid: str
    characteristics: tuple[Characteristic, ...]


def standard(short):
    return f"0000{short}-0000-1000-8000-00805f9b34fb"


@dataclass(frozen=True)
class Advertisement:
    flags: int
    interval_range: tuple[int, int]
    local_name: str | None

    def passive_payload(self) -> bytes:
        low, high = self.interval_range
        return (
            bytes([2, 1, self.flags, 5, 0x12])
            + low.to_bytes(2, "little")
            + high.to_bytes(2, "little")
        )


class VirtualScale:
    def __init__(self, suffix: str, *, assume_live_reply=False):
        self.assume_live_reply = assume_live_reply
        self.name = f"B_P_{suffix}"
        self.awake = False
        self.connected = False
        self.listener = None
        self.session = None
        self.live = False
        self.weighing = False

    def wake(self):
        self.awake = True

    def sleep(self):
        self.disconnect()
        self.awake = False

    async def __aenter__(self):
        if not self.awake:
            raise TimeoutError
        self.connected = True
        return self

    async def __aexit__(self, *exc):
        self.disconnect()

    def disconnect(self):
        self.connected = False
        self.listener = None
        self.session = None
        self.live = False
        self.weighing = False

    @property
    def is_connected(self):
        return self.connected

    async def start_notify(self, uuid, callback):
        if not self.connected or uuid != self.services[2].characteristics[0].uuid:
            raise ConnectionError
        self.listener = callback

    async def stop_notify(self, uuid):
        if uuid != self.services[2].characteristics[0].uuid:
            raise ValueError("Unknown notification characteristic")
        self.listener = None

    async def write_gatt_char(self, uuid, data, *, response):
        if not self.connected or self.listener is None:
            raise ConnectionError
        if not response or uuid != self.services[2].characteristics[1].uuid:
            raise ValueError("Expected UART write with response")
        if len(data) != 8:
            raise ValueError("Invalid command length")
        mask = data[0] ^ 0xAA
        packet = bytes(v ^ mask for v in data)
        if packet[-1] != 0x55 or reduce(xor, packet[:-1]):
            raise ValueError("Malformed command")
        op = packet[1:3]
        token = packet[3:6]
        if op == b"\x09\x01" and mask == 0xB7 and self.session is None:
            self.session = token
        elif self.session is None or token != self.session:
            raise ValueError("Wrong session")
        elif op == b"\x09\x02" and mask == 0xB7 ^ (token[0] & 240) ^ (token[2] & 15):
            if not self.assume_live_reply:
                return
            self.live = True
        elif op == b"\x01\x00" and self.live and mask == 0xA5:
            self.weighing = True
            return
        else:
            raise ValueError("Unexpected operation")
        # The Windows capture shows the notification preceding write completion.
        header = b"\xaa" + bytes.fromhex(self.name[4:]) + b"\xaa\xbb\x07"
        self.listener(
            self.services[2].characteristics[0],
            header + bytes([reduce(xor, header), 85]),
        )

    @property
    def services(self):
        if not self.connected:
            raise ConnectionError
        return (
            Service(
                standard("1801"), (Characteristic(standard("2a05"), ("indicate",)),)
            ),
            Service(
                standard("1800"),
                tuple(
                    Characteristic(standard(u), ("read",))
                    for u in ("2a00", "2a01", "2aa6")
                ),
            ),
            Service(
                "6e400001-b5a3-f393-e0a9-e50e24dcca9e",
                (
                    Characteristic(
                        "6e400003-b5a3-f393-e0a9-e50e24dcca9e", ("notify",), 41
                    ),
                    Characteristic("6e400002-b5a3-f393-e0a9-e50e24dcca9e", ("write",)),
                ),
            ),
        )

    async def read_gatt_char(self, uuid):
        if not self.connected:
            raise ConnectionError
        if uuid == standard("2a00"):
            return self.name.encode("ascii")
        raise NotImplementedError(uuid)

    def scan(self, *, active: bool) -> Advertisement | None:
        if not self.awake:
            return None
        return Advertisement(6, (32, 64), self.name if active else None)
