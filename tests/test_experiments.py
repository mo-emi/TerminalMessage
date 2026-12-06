"""Check experiment coverage and the interpretation of reported metrics."""

import csv
import tempfile
import unittest
from pathlib import Path

from experiment import run as run_bursts
from random_experiment import run as run_random


class ExperimentTest(unittest.TestCase):
    def test_random_experiment_has_both_error_rates_and_recovery_share(self):
        with tempfile.TemporaryDirectory() as directory:
            rows, summary = run_random(Path(directory), seeds=2)
            self.assertEqual(len(rows), 72)
            self.assertEqual(len(summary), 12)
            for row in rows:
                self.assertEqual(int(row["fully_restored"]),
                                 int(row["result_errors"] == 0))
                self.assertEqual(float(row["redundancy_factor"]),
                                 int(row["channel_bits"]) / int(row["source_bits"]))
            for item in summary:
                self.assertEqual(item["runs"], 6)
                self.assertAlmostEqual(
                    float(item["channel_ber"]),
                    item["total_channel_errors"] / item["total_channel_bits"],
                    places=5)
                self.assertAlmostEqual(
                    float(item["result_ber"]),
                    item["total_result_errors"] / item["total_source_bits"],
                    places=5)
                if item["flip_probability"] == 0:
                    self.assertEqual(item["fully_restored_count"], 6)
            self.assertTrue((Path(directory) / "random_summary_by_message.csv").exists())

    def test_burst_experiment_covers_all_valid_start_positions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "burst.csv"
            run_bursts(path)
            with path.open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 5_253)
            self.assertTrue(all(int(row["fully_restored"]) ==
                                int(int(row["result_errors"]) == 0)
                                for row in rows))
            self.assertTrue(all(int(row["burst_start"]) +
                                int(row["burst_length"]) - 1 <=
                                int(row["channel_bits"]) for row in rows))


if __name__ == "__main__":
    unittest.main()
