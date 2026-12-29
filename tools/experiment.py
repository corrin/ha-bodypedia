"""A bounded, single-connection experiment using the SDK's live weight path."""

import asyncio
from dataclasses import asdict
from secrets import token_bytes

from custom_components.bodypedia.frames import (
    LiveFrames,
    Requests,
    is_reply,
    parse_weight_fields,
)
from custom_components.bodypedia.protocol import COMMAND


class Experiment:
    def __init__(self, client, name, record):
        self.client = client
        self.serial = bytes.fromhex(name.removeprefix("B_P_"))
        self.record = record
        self.requests = Requests(token_bytes(3))
        self.reply = asyncio.Event()
        self.disconnected = asyncio.Event()
        self.frames = LiveFrames()
        self.stage = "subscribed"
        self.readings = 0
        self.stable = 0
        self.keepalives = 0
        self.last_rx = self.last_tx = 0.0

    def disconnect(self):
        self.disconnected.set()
        self.reply.set()

    def receive(self, packet):
        self.last_rx = asyncio.get_running_loop().time()
        if is_reply(packet, self.serial):
            self.record("session_reply", self.stage, info=packet[7])
            if self.stage in {"hello", "live"}:
                self.reply.set()
            return
        if self.stage not in {"live", "weigh", "listening"}:
            self.record("unexpected_packet", self.stage)
            return
        for frame in self.frames.feed(packet):
            self.record("live_frame", frame.hex(), message_type=frame[1])
            if frame[1] in (1, 2):
                weight = parse_weight_fields(frame)
                self.readings += 1
                self.stable += int(weight.stable_weight > 0)
                self.record("weight", asdict(weight))

    async def send(self, command, packet, *, expect_reply=False):
        if self.disconnected.is_set() or not self.client.is_connected:
            raise ConnectionError("Scale disconnected")
        # The scale can notify before Bleak returns the write acknowledgement.
        self.reply.clear()
        self.record(
            "command_attempt", packet.hex(), command=command, characteristic=COMMAND
        )
        async with asyncio.timeout(2):
            await self.client.write_gatt_char(COMMAND, packet, response=True)
            self.last_tx = asyncio.get_running_loop().time()
            self.record("command_acknowledged", command)
            if expect_reply:
                await self.reply.wait()
                if self.disconnected.is_set():
                    raise ConnectionError("Disconnected waiting for a session reply")

    async def run(self, seconds, *, settle_ms=0):
        status = "incomplete"
        try:
            self.stage = "hello"
            await self.send("hello", self.requests.hello(), expect_reply=True)
            if settle_ms:
                self.stage = "settling"
                self.record("settle_ms", settle_ms)
                await asyncio.sleep(settle_ms / 1000)
            self.stage = "live"
            await self.send("live", self.requests.live(), expect_reply=True)
            self.stage = "weigh"
            await self.send("weigh", self.requests.weigh())
            self.stage = "listening"
            self.record("ready", seconds)
            print(
                "Weight request acknowledged. Record the displayed value and unit.",
                flush=True,
            )
            loop = asyncio.get_running_loop()
            deadline = loop.time() + seconds
            while not self.disconnected.is_set():
                remaining = deadline - loop.time()
                if remaining <= 0:
                    break
                try:
                    await asyncio.wait_for(self.disconnected.wait(), min(1, remaining))
                except TimeoutError:
                    now = loop.time()
                    if now >= deadline:
                        break
                    if now - min(self.last_rx, self.last_tx) >= 5:
                        await self.send("keepalive", self.requests.live())
                        self.keepalives += 1
            status = "disconnected" if self.disconnected.is_set() else "deadline"
        except TimeoutError as err:
            reason = f"Timed out during {self.stage}"
            self.record("stage_timeout", self.stage)
            raise TimeoutError(reason) from err
        finally:
            self.record(
                "experiment_summary",
                status,
                stage=self.stage,
                readings=self.readings,
                stable_frames=self.stable,
                keepalives=self.keepalives,
                pending_bytes=len(self.frames.pending),
                discarded_bytes=self.frames.discarded,
            )
