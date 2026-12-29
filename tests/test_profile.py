"""Exercise the inspection path with a stateful peripheral."""

from unittest import IsolatedAsyncioTestCase

from custom_components.bodypedia.protocol import DEVICE_NAME, inspect_profile
from tests.virtual_scale import VirtualScale


class ProfileTests(IsolatedAsyncioTestCase):
    async def test_inspect_and_disconnect(self):
        scale = VirtualScale("00000002")
        scale.wake()
        async with scale as client:
            services = await inspect_profile(client)
            self.assertEqual(len(services), 3)
            self.assertNotIn(scale.name, str(services))
        with self.assertRaises(ConnectionError):
            await scale.read_gatt_char(DEVICE_NAME)

    async def test_unrecognised_name(self):
        scale = VirtualScale("bad")
        scale.wake()
        with self.assertRaises(ValueError):
            async with scale as client:
                await inspect_profile(client)
        self.assertFalse(scale.connected)

    async def test_sleep_ends_session(self):
        scale = VirtualScale("00000003")
        scale.wake()
        async with scale as client:
            scale.sleep()
            with self.assertRaises(ConnectionError):
                await inspect_profile(client)
