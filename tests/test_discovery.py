"""Discovery behavior across independent wake cycles."""

import unittest

from custom_components.bodypedia.discovery import matches_name
from tests.virtual_scale import VirtualScale


class DiscoveryTests(unittest.TestCase):
    def test_wake_scan_sleep(self):
        scale = VirtualScale("00000001")
        for _ in range(2):
            self.assertIsNone(scale.scan(active=True))
            scale.wake()
            passive = scale.scan(active=False)
            self.assertEqual(
                passive.passive_payload(), bytes.fromhex("02 01 06 05 12 20 00 40 00")
            )
            self.assertFalse(matches_name(passive.local_name))
            self.assertTrue(matches_name(scale.scan(active=True).local_name))
            self.assertIsNone(scale.scan(active=False).local_name)
            scale.sleep()
            self.assertIsNone(scale.scan(active=False))

    def test_prefix_alone_is_insufficient(self):
        for name in ("B_P_", "B_P_1234567", "B_P_0000000G", "B_P_123456789"):
            self.assertFalse(matches_name(name))
