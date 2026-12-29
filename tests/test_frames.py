"""Structural checks against the Android SDK request and field layouts."""

from unittest import TestCase

from custom_components.bodypedia.frames import handshake, parse_weight_fields


class FrameTests(TestCase):
    def test_session_request_structure(self):
        request = handshake()
        self.assertEqual(len(request), 8)
        self.assertEqual(request[:3], bytes.fromhex("1d be b6"))
        self.assertEqual(request[-1], 0xE2)
        checksum = 0
        for value in request[:6]:
            checksum ^= value
        self.assertEqual(checksum, request[6] ^ 0xB7)

    def test_no_reading_from_incomplete_message(self):
        for size in range(2, 16):
            with self.assertRaises(ValueError):
                parse_weight_fields(b"\xaa\x01" + bytes(size - 2))

    def test_advertisement_is_not_weight(self):
        with self.assertRaises(ValueError):
            parse_weight_fields(bytes.fromhex("02 01 06 05 12 20 00 40 00"))
