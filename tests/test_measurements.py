"""Boundary checks with synthetic SDK structures, never personal recordings."""

import asyncio
from functools import reduce
from operator import xor
from struct import pack
from unittest import IsolatedAsyncioTestCase

from virtual_scale import VirtualScale

from custom_components.bodypedia.composition import report, resource
from custom_components.bodypedia.measurements import decode
from custom_components.bodypedia.protocol import NOTIFY
from custom_components.bodypedia.session import Experiment


def frame(payload, size=30):
    data = (bytes([170]) + payload).ljust(size - 2, b"\0")
    return data + bytes([reduce(xor, data), 85])


class Tests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.scale = VirtualScale("00000003", assume_live_reply=True)
        self.scale.wake()
        await self.enterAsyncContext(self.scale)
        self.events = []

        def record(key, value, **fields):
            self.events.append((key, value))

        self.client = Experiment(self.scale, self.scale.name, record)
        await self.scale.start_notify(NOTIFY, lambda _, p: self.client.receive(p))

    async def test_clock_sync_and_generated_load(self):
        from datetime import datetime

        self.scale.assume_live_reply = False
        self.scale.set_load(144)
        await self.client.run(
            60,
            sync_clock=True,
            stop_on_stable=True,
            local_now=lambda: datetime(2025, 2, 1, 13, 5, 6),
        )
        self.assertEqual(self.scale.clock, {1: bytes([25, 2, 1]), 2: bytes([13, 5, 6])})
        self.assertEqual(dict(self.events)["weight"]["stable_weight"], 14.4)
        self.assertEqual(dict(self.events)["experiment_summary"], "stable")
        self.assertFalse(self.scale.body or self.scale.setup)

    def test_pending_and_error_are_not_electrode_values(self):
        for state, expected in ((2, "impedance_pending"), (245, "impedance_error")):
            event, data = decode(frame(bytes([5, 1, 1]) + bytes(23) + bytes([state])))
            self.assertEqual(event, expected)
            self.assertNotIn("segments", data)

    async def test_body_request_on_asynchronous_stability(self):
        self.scale.assume_live_reply = False
        async with asyncio.timeout(0.5):
            async with asyncio.TaskGroup() as group:
                group.create_task(self.client.run(60, sync_clock=True, body=True))
                while not self.scale.weighing:
                    await asyncio.sleep(0)
                self.assertFalse(self.scale.body)
                self.scale.set_load(123)
                while not self.scale.body:
                    await asyncio.sleep(0)
                self.client.disconnect()
        self.assertEqual(
            [v for k, v in self.events if k == "command_acknowledged"],
            ["hello", "date", "time", "live", "weigh", "body", "body_parameter"],
        )

    def test_android_body_parameter(self):
        packet = self.client.requests.body_parameter()
        decoded = bytes(v ^ 0xA5 for v in packet)
        self.assertEqual(decoded[:6], pack(">BBBBH", 170, 6, 3, 0, 8960))

    async def test_manual_body_session(self):
        self.scale.live_samples = [frame(pack(">BBiiiB", 1, 0, 20, 120, 121, 0))]
        for frequency in (1, 5, 8):
            self.scale.live_samples.append(
                frame(
                    pack(
                        ">BBB4x4H8xHBB",
                        5,
                        1,
                        frequency,
                        101,
                        102,
                        103,
                        104,
                        105,
                        5,
                        240,
                    )
                )
            )
        await self.client.run(0.01, sync_clock=True, setup=True, body=True)
        self.assertEqual(set(self.scale.clock), {1, 2})
        self.assertTrue(self.scale.setup and self.scale.body)
        self.assertEqual(dict(self.events)["weight"]["stable_weight"], 12.1)
        bands = {
            v["frequency_khz"]: v["segments"]
            for k, v in self.events
            if k == "impedance"
        }
        result = resource(12.1, bands)
        self.assertEqual(len(result), 16)
        self.assertEqual(result["p3"], 121)
        self.assertEqual(result["ra_50k_r"], 102)
        self.assertEqual(result["tr_250k_r"], 105)
        self.assertEqual(self.client.frames.discarded, 0)

    async def test_offline_records(self):
        self.scale.records = [
            frame(pack(">7Bi15H", 8, 25, 12, day, 11, 15, 59, 301, *range(15)), 50)
            for day in (1, 2)
        ]
        await self.client.run(0, history_count=2)
        result = [v for k, v in self.events if k == "history"]
        self.assertEqual(len(result), 2)
        self.assertEqual(result[1]["local_time"], "2025-12-02T11:15:59")
        self.assertEqual(result[0]["segments"]["250"]["trunk"], 14)
        self.assertFalse(self.scale.live)
        self.assertFalse(self.scale.clock)

    async def test_no_mixed_history_and_settings(self):
        with self.assertRaises(ValueError):
            await self.client.run(0, history_count=2, sync_clock=True)
        self.assertIsNone(self.scale.session)

    async def test_unit_is_explicit(self):
        await self.client.run(0, unit=2)
        self.assertEqual(self.scale.unit, 2)
        self.assertFalse(self.scale.clock or self.scale.setup or self.scale.body)

    def test_no_report_from_raw_segments(self):
        with self.assertRaises(ValueError):
            report(values=[120] * 15, height_cm=175, sex_code=1, weight_kg=70)
        with self.assertRaises(ValueError):
            resource(70, {})
        with self.assertRaises(ValueError):
            decode(bytes(30))

    def test_numeric_response_threshold(self):
        values = [0] * 65
        values[20] = 1000
        values[1] = 100000
        values[2] = 30000
        values[18] = 40000
        values[5] = 23111
        args = {"values": values, "weight_kg": 80, "height_cm": 200, "sex_code": 1}
        result = report(**args)
        self.assertEqual(result["body_fat_percent"], 10)
        self.assertEqual(result["fat_mass_kg"], 8)
        self.assertEqual(result["muscle_mass_kg"], 69)
        self.assertEqual(result["water_kg"], 58)
        self.assertEqual(result["segment_muscle_kg"]["left_arm"], 2.31)
        self.assertEqual(result["bmi"], 20)
        values[20] = 2000
        self.assertEqual(report(**args)["body_fat_percent"], 18)
        args["sex_code"] = 2
        values[20] = 1800
        self.assertEqual(report(**args)["body_fat_percent"], 18)
