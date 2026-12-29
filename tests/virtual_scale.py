"""Behavioral model of the observed discovery phase."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Characteristic:
    uuid: str
    properties: tuple[str, ...]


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
    def __init__(self, suffix: str):
        self.name = f"B_P_{suffix}"
        self.awake = False
        self.connected = False

    def wake(self):
        self.awake = True

    def sleep(self):
        self.connected = False
        self.awake = False

    async def __aenter__(self):
        if not self.awake:
            raise TimeoutError
        self.connected = True
        return self

    async def __aexit__(self, *exc):
        self.connected = False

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
                    Characteristic("6e400003-b5a3-f393-e0a9-e50e24dcca9e", ("notify",)),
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
