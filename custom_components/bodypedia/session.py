"""A bounded, single-connection experiment using the SDK's live weight path."""

import asyncio
from datetime import datetime
from secrets import token_bytes

from .flutter import BODY_DELAY_MS
from .frames import LiveFrames, Requests, is_reply
from .measurements import BodyScan, decode
from .protocol import COMMAND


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
        self.changed = asyncio.Event()
        self.stable_weight = None
        self.stable_since = None
        self.reset_scan()
        self.keepalives = 0
        self.last_rx = self.last_tx = 0.0
        self.history_received = asyncio.Event()
        self.records = 0

    def disconnect(self):
        self.disconnected.set()
        self.changed.set()
        self.reply.set()
        self.history_received.set()

    def receive(self, packet):
        if self.disconnected.is_set():
            return
        self.last_rx = asyncio.get_running_loop().time()
        if is_reply(packet, self.serial):
            self.record("session_reply", self.stage, info=packet[7])
            if self.stage in {"hello", "live", "date", "time"}:
                self.reply.set()
            return
        if self.stage not in {
            "weigh",
            "listening",
            "history",
            "body",
            "progress",
            "keepalive",
        }:
            self.record("unexpected_packet", self.stage)
            return
        before = self.frames.discarded
        frames = self.frames.feed(packet)
        if self.frames.discarded != before:
            self.record("stream_gap", self.frames.discarded - before)
            self.reset_scan()
            self.stable_weight = self.stable_since = None
            self.changed.set()
        for frame in frames:
            self.record(
                "history_frame" if len(frame) == 50 else "live_frame",
                frame.hex(),
                message_type=frame[1],
            )
            try:
                event, data = decode(frame)
            except ValueError as err:
                self.record("invalid_frame", str(err))
                self.reset_scan()
                continue
            self.record(event, data)
            if event == "impedance":
                self.scan_sample(data)
            elif event == "impedance_error":
                self.reset_scan()
            if event == "weight":
                self.readings += 1
                value = data["stable_weight"]
                self.stable += int(value > 0)
                if self.stable_weight != value:
                    self.stable_weight = value
                    self.stable_since = self.last_rx if value > 0 else None
                    self.changed.set()
            elif event == "history" and not self.history_received.is_set():
                self.records += 1
                self.history_received.set()

    def reset_scan(self):
        self.scan = BodyScan()
        self.feedback_enabled = False
        self.feedback = asyncio.Queue(maxsize=16)

    def scan_sample(self, data):
        try:
            percent = self.scan.accept(data)
        except ValueError as err:
            self.record("invalid_scan", str(err))
            self.reset_scan()
            return
        if percent is None:
            return
        self.record("scan_progress", percent)
        if self.feedback_enabled:
            if self.feedback.full():
                self.record("feedback_overflow", percent)
                self.reset_scan()
                return
            self.feedback.put_nowait(percent)
            self.changed.set()
        if percent == 100:
            error = self.scan.completion_error()
            self.record("scan_validation_error" if error else "scan_complete", error)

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

    async def run(
        self,
        seconds,
        *,
        settle_ms=0,
        sync_clock=False,
        stop_on_stable=False,
        local_now=datetime.now,
        setup=False,
        history_count=0,
        body=False,
        body_feedback=False,
        flutter_timing=False,
        unit=None,
    ):
        if (body_feedback or flutter_timing) and not body:
            raise ValueError("Progress feedback and timing require explicit body mode")
        if stop_on_stable and (body or history_count):
            raise ValueError("Early stop requires a weight session")
        if (
            type(history_count) is not int
            or not 0 <= history_count <= 100
            or (history_count and (body or unit or setup or sync_clock or settle_ms))
        ):
            raise ValueError("History requires a separate session of up to 100 records")
        if unit is not None and (body or type(unit) is not int or unit not in (1, 2)):
            raise ValueError("Expected one valid unit code without body mode")
        status = "incomplete"
        try:
            self.stage = "hello"
            await self.send("hello", self.requests.hello(), expect_reply=True)
            if history_count:
                self.stage = "history"
                self.frames = self.requests.history_stream()
                for index in range(history_count):
                    self.history_received.clear()
                    self.record("record_index", index)
                    await self.send("history", self.requests.history(index))
                    await asyncio.wait_for(self.history_received.wait(), 2)
                    if self.disconnected.is_set():
                        raise ConnectionError("Disconnected reading history")
                status = "history_complete"
                return
            if sync_clock:
                for phase, request in zip(
                    ("date", "time"), self.requests.clock(local_now()), strict=True
                ):
                    self.stage = phase
                    await self.send(phase, request, expect_reply=True)
            if settle_ms:
                self.stage = "settling"
                self.record("settle_ms", settle_ms)
                await asyncio.sleep(settle_ms / 1000)
            self.stage = "live"
            await self.send("live", self.requests.live(), expect_reply=True)
            if setup:
                self.stage = "setup"
                await self.send("setup", self.requests.setup())
            if unit is not None:
                self.stage = "units"
                await self.send("units", self.requests.unit(unit))
            self.stage = "weigh"
            await self.send("weigh", self.requests.weigh())
            self.stage = "listening"
            self.record("ready", seconds)
            status = await self.listen(
                seconds, stop_on_stable, body, body_feedback, flutter_timing
            )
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
                history_records=self.records,
                stable_frames=self.stable,
                keepalives=self.keepalives,
                pending_bytes=len(self.frames.pending),
                discarded_bytes=self.frames.discarded,
            )

    async def listen(
        self, seconds, stop_on_stable, body, body_feedback, flutter_timing
    ):
        loop = asyncio.get_running_loop()
        deadline = loop.time() + seconds
        delay = BODY_DELAY_MS / 1000 if flutter_timing else 0
        if flutter_timing:
            self.record("body_delay_ms", BODY_DELAY_MS)
        while not self.disconnected.is_set():
            self.changed.clear()
            now = loop.time()
            if stop_on_stable and self.stable:
                return "stable"
            if now >= deadline:
                break

            # Re-evaluate the current load on every wake, including during the delay.
            wake_at = deadline
            if body and self.stable_since is not None:
                due = self.stable_since + delay
                if now >= due:
                    self.reset_scan()
                    self.feedback_enabled = body_feedback
                    self.stage = "body"
                    await self.send("body", self.requests.body())
                    await self.send("body_parameter", self.requests.body_parameter())
                    body = False
                    self.stage = "listening"
                    continue
                wake_at = min(wake_at, due)

            if self.feedback_enabled and not self.feedback.empty():
                percent = self.feedback.get_nowait()
                self.stage = "progress"
                await self.send("progress", self.requests.body_parameter(percent))
                self.stage = "listening"
                continue

            # Both directions can go idle. Rate-limit probes even if none gets a reply.
            keepalive_at = max(min(self.last_rx, self.last_tx) + 5, self.last_tx + 1)
            if now >= keepalive_at:
                self.stage = "keepalive"
                await self.send("keepalive", self.requests.live())
                self.stage = "listening"
                self.keepalives += 1
                continue
            try:
                await asyncio.wait_for(
                    self.changed.wait(), min(wake_at, keepalive_at) - now
                )
            except TimeoutError:
                continue
        return "disconnected" if self.disconnected.is_set() else "deadline"
