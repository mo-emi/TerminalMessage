"""Checks for the optional SQLite history's retention view and ordering."""

import tempfile
import unittest
from pathlib import Path

from channel_lab import ChatStore


class ChatStoreTest(unittest.TestCase):
    def test_recent_returns_last_twenty_in_chronological_order(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ChatStore(Path(directory) / "history.sqlite3")
            try:
                for index in range(25):
                    store.save("Игорь", f"Сообщение {index}", "repeat3")
                recent = store.recent()
                self.assertEqual(len(recent), 20)
                self.assertEqual(recent[0][:3],
                                 ("Игорь", "Сообщение 5", "repeat3"))
                self.assertEqual(recent[-1][:3],
                                 ("Игорь", "Сообщение 24", "repeat3"))
                self.assertTrue(recent[-1][3].endswith("Z"))
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
