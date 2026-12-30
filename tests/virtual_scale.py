"""Discovery and session model for the observed Bluetooth profile."""

import asyncio
from dataclasses import dataclass
from functools import reduce
from operator import xor
from struct import pack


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
    def __init__(self, suffix: str, *, assume_live_reply=False, reply_after_ack=False):
        self.reply_after_ack = reply_after_ack
        self.assume_live_reply = assume_live_reply
        self.name = f"B_P_{suffix}"
        self.awake = False
        self.connected = False
        self.listener = None
        self.session = None
        self.live = False
        self.weighing = False
        self.records = []
        self.live_samples = []
        self.load_tenths = None
        self.clock = {}
        self.clock_steps = []
        self.unit = None
        self.body = False
        self.progress = []
        self.require_feedback = False
        self.stall_at_zero = False
        self.scan_step = 0
        self.setup = False

    def wake(self):
        self.awake = True

    def set_load(self, tenths):
        if not self.awake or type(tenths) is not int or tenths < 0:
            raise ValueError("Expected a nonnegative load on an awake scale")
        self.load_tenths = tenths
        if self.weighing:
            self.emit_load()

    def emit_load(self):
        value = self.load_tenths
        data = pack(">BBBiiiB", 170, 1, 1, 0, value, value, 0).ljust(28, b"\0")
        self.emit(data + bytes([reduce(xor, data), 85]), 0xA5)

    def sleep(self):
        self.disconnect()
        self.load_tenths = None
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
        self.setup = self.body = False
        self.clock_steps.clear()
        self.scan_step = 0
        self.progress.clear()

    def emit_stalled_scan(self):
        """Zero electrode values and progress precede device error 245."""
        for state in (*range(10), 245, 245):
            data = bytes([170, 5, 1, 1]) + bytes(23) + bytes([state])
            self.emit(data + bytes([reduce(xor, data), 85]), 0xA5)

    def next_step(self):
        """Hypothesis for tests: one valid progress write releases the next step."""
        if self.scan_step == 15:
            return
        band, step = divmod(self.scan_step, 5)
        self.scan_step += 1
        readings = [400 - 50 * band + segment for segment in range(5)]
        data = pack(
            ">BBBB4x4H8xHBB", 170, 5, 1, (1, 5, 8)[band], *readings, step + 1, 1
        )
        self.emit(data + bytes([reduce(xor, data), 85]), 0xA5)

    def emit(self, frame, mask):
        if reduce(xor, frame[:-1]) or frame[-1] != 85:
            raise ValueError("Invalid model fixture")
        for offset in range(0, len(frame), 10):
            self.listener(
                self.services[2].characteristics[0],
                bytes(x ^ mask for x in frame[offset : offset + 10]),
            )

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
        elif self.session is None:
            raise ValueError("Wrong session")
        elif op in (b"\x08\x01", b"\x08\x02", b"\x09\x04"):
            if mask != 0xB7 ^ (self.session[0] & 240) ^ (self.session[2] & 15):
                raise ValueError("Wrong control encoding")
            if op[0] == 9:
                if token[0] < len(self.records):
                    self.emit(self.records[token[0]], mask)
                return
            self.clock[op[1]] = token
            self.clock_steps.append(op[1])
        elif (
            self.live
            and mask == 165
            and op in (b"\x06\x02", b"\x07\x01", b"\x05\x02", b"\x06\x03")
        ):
            if op[0] == 7:
                self.unit = token[1]
            elif op[0] == 5:
                self.body = True
            elif op[1] == 2:
                self.setup = True
            elif op == b"\x06\x03" and token[0]:
                if not self.body or token[0] > 100 or token[1:] != bytes([47, 0]):
                    raise ValueError("Unexpected progress feedback")
                self.progress.append(token[0])
                if self.require_feedback:
                    if token[0] != self.scan_step * 100 // 15:
                        raise ValueError("Feedback does not match the current step")
                    self.next_step()
            elif self.stall_at_zero:
                if not self.body or token != bytes([0, 35, 0]):
                    raise ValueError("Expected initial scan parameter")
                self.emit_stalled_scan()
            elif self.require_feedback:
                if not self.body or token != bytes([0, 35, 0]):
                    raise ValueError("Expected initial scan parameter")
                self.next_step()
            else:
                for frame in self.live_samples:
                    if frame[1] == 5:
                        self.emit(frame, mask)
            return
        elif token != self.session:
            raise ValueError("Wrong session")
        elif op == b"\x09\x02" and mask == 0xB7 ^ (token[0] & 240) ^ (token[2] & 15):
            if not self.assume_live_reply and self.clock_steps != [1, 2]:
                return
            self.live = True
        elif op == b"\x01\x00" and self.live and mask == 0xA5:
            self.weighing = True
            if self.load_tenths is not None:
                self.emit_load()
            for frame in self.live_samples:
                if frame[1] in (1, 2):
                    self.emit(frame, mask)
            return
        else:
            raise ValueError("Unexpected operation")
        header = b"\xaa" + bytes.fromhex(self.name[4:]) + b"\xaa\xbb\x07"
        packet = header + bytes([reduce(xor, header), 85])
        listener = self.listener
        characteristic = self.services[2].characteristics[0]

        def deliver():
            if listener is self.listener and self.connected:
                listener(characteristic, packet)

        if self.reply_after_ack:
            asyncio.get_running_loop().call_soon(deliver)
        else:
            deliver()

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
