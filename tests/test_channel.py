"""Behavioral checks for signal formation and error-correcting limits."""

import unittest

from channel_lab import (corrupt, decode, demodulate, differences, encode,
                         form_signal, to_bits)


class ChannelModelTest(unittest.TestCase):
    def test_two_level_signal_round_trip(self):
        self.assertEqual(form_signal("0101"), [-1, 1, -1, 1])
        self.assertEqual(demodulate([-1, 1, -1, 1]), "0101")
        with self.assertRaises(ValueError):
            form_signal("012")
        with self.assertRaisesRegex(ValueError, "exceeds"):
            corrupt("0101", "burst", burst_start=5, burst_length=2)

    def test_every_fourth_is_restored_with_repetition(self):
        for message in ("Привет", "hello", "0", "🙂"):
            with self.subTest(message=message):
                original = to_bits(message)
                coded = encode(original, "repeat3")
                damaged = corrupt(coded, "every-fourth")
                self.assertEqual(decode(damaged, "repeat3"), original)
                self.assertEqual(differences(coded, damaged), len(coded) // 4)

    def test_burst_crossing_two_symbols_in_codeword_exceeds_limit(self):
        original = to_bits("Привет")
        coded = encode(original, "repeat3")
        damaged = corrupt(coded, "burst", burst_start=1, burst_length=2)
        self.assertNotEqual(decode(damaged, "repeat3"), original)

    def test_interleaving_repairs_short_bursts_without_extra_bits(self):
        for message in ("Привет", "0", "🙂"):
            original = to_bits(message)
            coded = encode(original, "repeat3-interleaved")
            self.assertEqual(len(coded), 3 * len(original))
            self.assertEqual(decode(coded, "repeat3-interleaved"), original)
            for start in range(1, len(coded) + 1):
                with self.subTest(message=message, start=start):
                    damaged = corrupt(coded, "burst", burst_start=start,
                                      burst_length=8)
                    self.assertEqual(decode(damaged, "repeat3-interleaved"),
                                     original)

    def test_interleaving_can_fail_for_nine_adjacent_errors(self):
        original = to_bits("Привет")
        coded = encode(original, "repeat3-interleaved")
        self.assertTrue(any(
            decode(corrupt(coded, "burst", burst_start=start,
                           burst_length=9), "repeat3-interleaved") != original
            for start in range(1, len(coded) - 8)
        ))


if __name__ == "__main__":
    unittest.main()
