"""Checks for length-prefixed framing under partial network reads."""

import json
import socket
import struct
import unittest

from channel_lab import (MAX_MESSAGE_BYTES, read_exact, receive, recv_frame,
                         to_bits, validate_message_size)


class FakeSocket:
    def __init__(self, pieces):
        self.pieces = iter(pieces)

    def recv(self, count):
        piece = next(self.pieces)
        if isinstance(piece, Exception):
            raise piece
        if len(piece) > count:
            raise AssertionError("Test supplied more bytes than requested")
        return piece


class FrameTest(unittest.TestCase):
    def test_message_limit_is_utf8_bytes_and_enforced_by_server(self):
        valid = "я" * (MAX_MESSAGE_BYTES // 2)
        validate_message_size(valid)
        self.assertEqual(receive({"scheme": "none", "bits": to_bits(valid)})["message"], valid)
        oversized = valid + "a"  # Exactly 8193 UTF-8 bytes.
        with self.assertRaisesRegex(ValueError, "8192 UTF-8 bytes"):
            validate_message_size(oversized)
        with self.assertRaisesRegex(ValueError, "8192 UTF-8 bytes"):
            receive({"scheme": "none", "bits": to_bits(oversized)})

    def test_fragmented_unicode_frame_is_reassembled(self):
        expected = {"message": "Привет"}
        payload = json.dumps(expected, ensure_ascii=False).encode("utf-8")
        header = struct.pack("!I", len(payload))
        fake = FakeSocket([socket.timeout(), header[:1], header[1:],
                           payload[:2], payload[2:7], payload[7:]])
        self.assertEqual(recv_frame(fake, allow_idle_timeout=True), expected)

    def test_timeout_in_middle_of_header_is_not_ignored(self):
        fake = FakeSocket([b"\x00", socket.timeout()])
        with self.assertRaises(socket.timeout):
            read_exact(fake, 4, allow_idle_timeout=True)


if __name__ == "__main__":
    unittest.main()
