"""Protocol invariants independent of household identities and measurements."""

from functools import reduce
from operator import xor
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from custom_components.bodypedia.frames import LiveFrames, Requests, is_reply
from custom_components.bodypedia.protocol import COMMAND, NOTIFY, inspect_profile
from custom_components.bodypedia.session import Experiment
from tests.virtual_scale import VirtualScale
from tools.capture import run


class ExperimentTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.scale = VirtualScale("00000002", assume_live_reply=True)
        self.scale.wake()
        await self.enterAsyncContext(self.scale)
        self.events = []

        def log(event, data, **fields):
            self.events.append((event, data, fields))

        self.session = Experiment(self.scale, self.scale.name, log)
        await self.scale.start_notify(
            NOTIFY, lambda _, payload: self.session.receive(payload)
        )

    async def test_early_reply_and_bounded_commands(self):
        await self.session.run(0, settle_ms=1)
        self.assertIn(("settle_ms", 1, {}), self.events)
        self.assertTrue(self.scale.weighing)
        self.assertEqual(
            [f["command"] for e, _, f in self.events if e == "command_attempt"],
            ["hello", "live", "weigh"],
        )
        names = [e for e, _, _ in self.events]
        self.assertLess(
            names.index("session_reply"), names.index("command_acknowledged")
        )
        self.assertEqual(self.session.readings, 0)
        await self.session.send("keepalive", self.session.requests.live())
        self.assertTrue(self.scale.weighing)

    async def test_early_weight_cannot_confirm_live_entry(self):
        self.session.stage = "live"
        self.scale.weighing = True
        self.scale.set_load(125)
        self.assertEqual(self.session.stable, 0)
        self.assertFalse(self.session.reply.is_set())

    async def test_late_weight_after_disconnect_is_ignored(self):
        await self.session.run(0)
        self.session.disconnect()
        self.scale.set_load(123)
        self.assertEqual(self.session.readings, 0)

    async def test_resync_breaks_pending_scan(self):
        await self.session.run(0)
        self.scale.set_load(123)
        self.session.feedback_enabled = True
        self.session.receive(bytes(30))
        self.assertIsNone(self.session.stable_since)
        self.assertFalse(self.session.feedback_enabled)
        self.assertIn("stream_gap", [e for e, _, _ in self.events])
        self.scale.set_load(124)
        self.assertEqual(self.session.stable_weight, 12.4)

    async def test_weight_during_keepalive(self):
        await self.session.run(0)
        self.session.stage = "keepalive"
        self.scale.set_load(123)
        self.assertEqual(self.session.readings, 1)
        self.assertEqual(self.session.stable, 1)

    async def test_reply_after_write_ack(self):
        self.scale.reply_after_ack = True
        await self.session.run(0)
        names = [e for e, _, _ in self.events]
        self.assertLess(
            names.index("command_acknowledged"), names.index("session_reply")
        )
        self.assertTrue(self.scale.weighing)

    async def test_wrong_identity_cannot_advance(self):
        self.session.serial = bytes(4)

        def deliver(_, payload):
            self.session.receive(payload)
            self.assertFalse(self.session.reply.is_set())
            self.session.disconnect()

        await self.scale.start_notify(NOTIFY, deliver)
        with self.assertRaises(ConnectionError):
            await self.session.run(0)
        self.assertFalse(self.scale.live)
        self.assertFalse(self.scale.weighing)

    async def test_profile_scan_mismatch(self):
        with self.assertRaises(ValueError):
            await inspect_profile(self.scale, expected_name="B_P_00000003")

    async def test_collector_runs_one_session(self):
        args = SimpleNamespace(
            address="TEST",
            settle_ms=0,
            attempts=3,
            experiment=True,
            handshake=False,
            seconds=0,
            scan_timeout=1,
        )

        async def scan(match, timeout):
            device = SimpleNamespace(address=args.address)
            advert = SimpleNamespace(
                local_name=self.scale.name,
                rssi=-65,
                tx_power=None,
                service_uuids=[],
                manufacturer_data={},
                service_data={},
            )
            self.assertTrue(match(device, advert))
            return device

        with (
            patch("tools.capture.BleakScanner.find_device_by_filter", scan),
            patch("tools.capture.BleakClient", return_value=self.scale) as factory,
        ):
            await run(args, self.session.record)
        factory.assert_called_once()
        self.assertFalse(self.scale.connected)
        self.assertEqual([e for e, _, _ in self.events].count("notification"), 2)
        self.assertEqual(
            [d for e, d, _ in self.events if e == "experiment_summary"], ["deadline"]
        )

    async def test_handshake_write_failure_stops_retries(self):
        async def fail_write(args, record):
            record("handshake_attempt", "example")
            raise ConnectionError("lost during write")

        with patch("tools.capture.capture", side_effect=fail_write) as capture:
            with self.assertRaises(ConnectionError):
                await run(SimpleNamespace(attempts=3), self.session.record)
            capture.assert_awaited_once()

    async def test_live_write_ack_without_notification_matches_capture(self):
        self.scale.assume_live_reply = False
        with self.assertRaisesRegex(TimeoutError, "during live"):
            await self.session.run(0)
        self.assertEqual(
            [d for e, d, _ in self.events if e == "command_acknowledged"],
            ["hello", "live"],
        )
        self.assertEqual(
            [d for e, d, _ in self.events if e == "session_reply"], ["hello"]
        )
        self.assertFalse(self.scale.weighing)
        self.assertEqual(self.session.readings, 0)

    async def test_write_ack_without_reply_stops_progress(self):
        await self.scale.start_notify(NOTIFY, lambda *_: None)
        with self.assertRaises(TimeoutError):
            await self.session.run(0)
        self.assertFalse(self.scale.live)
        self.assertEqual(
            [f["command"] for e, _, f in self.events if e == "command_attempt"],
            ["hello"],
        )

    async def test_sleep_resets_session(self):
        await self.session.run(0)
        self.scale.sleep()
        self.scale.wake()
        async with self.scale:
            await self.scale.start_notify(NOTIFY, lambda *_: None)
            with self.assertRaises(ValueError):
                await self.scale.write_gatt_char(
                    COMMAND, self.session.requests.weigh(), response=True
                )

    async def test_corrupt_reply(self):
        messages = []
        await self.scale.start_notify(
            NOTIFY, lambda _, payload: messages.append(payload)
        )
        await self.scale.write_gatt_char(
            COMMAND, Requests(b"abc").hello(), response=True
        )
        reply = bytearray(messages[0])
        self.assertTrue(is_reply(reply, self.session.serial))
        reply[8] ^= 1
        self.assertFalse(is_reply(reply, self.session.serial))

    def test_reassembly_recovers_after_noise_and_corruption(self):
        # A reserved type exercises framing without asserting a measurement.
        data = bytes([170, 127]) + bytes(range(26))
        frame = data + bytes([reduce(xor, data), 85])
        wire = bytes(v ^ 165 for v in frame)
        stream = LiveFrames()
        self.assertFalse(stream.feed(b"noise" + wire[:8]))
        self.assertFalse(stream.feed(wire[8:-2] + b"xx" + wire[:10]))
        self.assertEqual(stream.feed(wire[10:] + wire), [frame, frame])
        self.assertEqual(stream.discarded, 35)
        self.assertFalse(stream.pending)
