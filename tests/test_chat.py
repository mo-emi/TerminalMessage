"""End-to-end checks for the shared TCP chat and the original send mode."""

import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path

from channel_lab import (MAX_PENDING_EVENTS, ChatClient, ChatRoom, corrupt,
                         encode, recv_frame, send_frame, to_bits)


ROOT = Path(__file__).resolve().parents[1]


class ChatIntegrationTest(unittest.TestCase):
    def setUp(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.server = subprocess.Popen(
            [sys.executable, "-u", str(ROOT / "channel_lab.py"),
             "server", "--port", str(self.port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(50):
            try:
                self.first = socket.create_connection(("127.0.0.1", self.port), 1)
                self.first.settimeout(2)
                break
            except OSError:
                time.sleep(0.1)
        else:
            self.server.terminate()
            self.fail("Server did not start")

    def tearDown(self):
        self.first.close()
        self.server.terminate()
        try:
            self.server.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.server.kill()
            self.server.wait(timeout=3)

    def test_two_people_chat_and_old_send_still_works(self):
        with socket.create_connection(("127.0.0.1", self.port), 2) as second:
            second.settimeout(2)
            send_frame(self.first, {"type": "join", "name": "Игорь"})
            self.assertEqual(recv_frame(self.first)["type"], "joined")
            recv_frame(self.first)  # Join notice.
            send_frame(second, {"type": "join", "name": "Никита"})
            self.assertEqual(recv_frame(second)["type"], "joined")
            recv_frame(self.first)
            recv_frame(second)

            original = to_bits("Привет")
            damaged = corrupt(encode(original, "repeat3"), "every-fourth")
            send_frame(self.first, {"type": "chat", "scheme": "repeat3",
                                    "bits": damaged})
            for client in (self.first, second):
                event = recv_frame(client)
                self.assertEqual(event["name"], "Игорь")
                self.assertEqual(event["message"], "Привет")

            for noise in ("none", "every-fourth", "burst", "random"):
                damaged = corrupt(encode(original, "repeat3"), noise,
                                  burst_start=1, burst_length=1,
                                  flip_probability=0.01, seed=7)
                send_frame(self.first, {"type": "chat", "scheme": "repeat3",
                                        "bits": damaged})
                for client in (self.first, second):
                    event = recv_frame(client)
                    self.assertEqual(event["message"], "Привет", noise)

            interleaved = encode(original, "repeat3-interleaved")
            burst = corrupt(interleaved, "burst", burst_start=1,
                            burst_length=8)
            send_frame(second, {"type": "chat",
                                "scheme": "repeat3-interleaved", "bits": burst})
            for client in (self.first, second):
                event = recv_frame(client)
                self.assertEqual(event["name"], "Никита")
                self.assertEqual(event["message"], "Привет")

            with socket.create_connection(("127.0.0.1", self.port), 2) as old_client:
                old_client.settimeout(2)
                send_frame(old_client, {"scheme": "repeat3", "bits": damaged})
                self.assertEqual(recv_frame(old_client)["message"], "Привет")

            with socket.create_connection(("127.0.0.1", self.port), 2) as duplicate:
                duplicate.settimeout(2)
                send_frame(duplicate, {"type": "join", "name": "Игорь"})
                self.assertIn("error", recv_frame(duplicate))

            with socket.create_connection(("127.0.0.1", self.port), 2) as unsafe:
                unsafe.settimeout(2)
                send_frame(unsafe, {"scheme": "none",
                                    "bits": to_bits("\x1b[2J")})
                self.assertIn("error", recv_frame(unsafe))

            with socket.create_connection(("127.0.0.1", self.port), 2) as clean:
                clean.settimeout(2)
                source = to_bits("Привет")
                self.assertEqual(corrupt(source, "none"), source)
                send_frame(clean, {"scheme": "none", "bits": source})
                self.assertEqual(recv_frame(clean)["restored_bits"], source)

    def test_private_server_requires_invite_code(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            private_port = probe.getsockname()[1]
        private_server = subprocess.Popen(
            [sys.executable, "-u", str(ROOT / "channel_lab.py"),
             "server", "--port", str(private_port), "--invite"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        try:
            self.assertIn("Listening", private_server.stdout.readline())
            code = private_server.stdout.readline().removeprefix("Invite code: ").strip()
            self.assertTrue(code)
            self.assertIn("TLS:", private_server.stdout.readline())
            self.assertIn("Funnel:", private_server.stdout.readline())
            with socket.create_connection(("127.0.0.1", private_port), 2) as health:
                health.settimeout(2)
                send_frame(health, {"type": "health"})
                self.assertEqual(recv_frame(health), {
                    "type": "health", "service": "channel-lab", "invite_required": True})
            with socket.create_connection(("127.0.0.1", private_port), 2) as rejected:
                rejected.settimeout(2)
                send_frame(rejected, {"type": "join", "name": "Игорь"})
                self.assertIn("error", recv_frame(rejected))
            with socket.create_connection(("127.0.0.1", private_port), 2) as wrong:
                wrong.settimeout(2)
                send_frame(wrong, {"type": "join", "name": "Игорь",
                                   "invite": "wrong-code"})
                self.assertIn("error", recv_frame(wrong))
            with socket.create_connection(("127.0.0.1", private_port), 2) as accepted:
                accepted.settimeout(2)
                send_frame(accepted, {"type": "join", "name": "Игорь",
                                      "invite": code})
                self.assertEqual(recv_frame(accepted)["type"], "joined")
        finally:
            private_server.terminate()
            private_server.wait(timeout=3)
            private_server.stdout.close()

    def test_joined_client_receives_validation_error(self):
        send_frame(self.first, {"type": "join", "name": "Игорь"})
        self.assertEqual(recv_frame(self.first)["type"], "joined")
        recv_frame(self.first)  # Join notice.
        send_frame(self.first, {"type": "chat", "scheme": "repeat3",
                                "bits": "not-binary"})
        event = recv_frame(self.first)
        self.assertEqual(event["type"], "error")
        self.assertIn("Bit stream", event["error"])

    def test_disconnected_server_releases_interactive_client(self):
        client = subprocess.Popen(
            [sys.executable, "-u", str(ROOT / "channel_lab.py"),
             "connect", "--name", "Игорь", "--port", str(self.port)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True,
        )
        try:
            time.sleep(0.3)
            self.server.terminate()
            self.assertEqual(client.wait(timeout=3), 0)
        finally:
            if client.poll() is None:
                client.kill()
                client.wait(timeout=3)
            client.stdin.close()
            client.stdout.close()
            client.stderr.close()

    def test_departure_notifies_remaining_client_without_stopping_chat(self):
        with socket.create_connection(("127.0.0.1", self.port), 2) as second:
            second.settimeout(2)
            send_frame(self.first, {"type": "join", "name": "Игорь"})
            self.assertEqual(recv_frame(self.first)["type"], "joined")
            recv_frame(self.first)
            send_frame(second, {"type": "join", "name": "Никита"})
            self.assertEqual(recv_frame(second)["type"], "joined")
            recv_frame(self.first)
            recv_frame(second)
            self.first.close()
            departure = recv_frame(second)
            self.assertEqual(departure["type"], "notice")
            self.assertIn("Игорь left", departure["message"])
            send_frame(second, {"type": "chat", "scheme": "none",
                                "bits": to_bits("Продолжаем")})
            self.assertEqual(recv_frame(second)["message"], "Продолжаем")

    def test_connection_limit_rejects_sixty_fifth_connection(self):
        occupied = []
        try:
            for _ in range(63):
                occupied.append(socket.create_connection(
                    ("127.0.0.1", self.port), timeout=2))
            time.sleep(0.2)  # Let the server accept all occupied sockets.
            with socket.create_connection(("127.0.0.1", self.port), 2) as extra:
                extra.settimeout(2)
                self.assertEqual(extra.recv(1), b"")
        finally:
            for connection in occupied:
                connection.close()

    def test_two_terminal_clients_exchange_message(self):
        def start(name):
            return subprocess.Popen(
                [sys.executable, "-u", str(ROOT / "channel_lab.py"),
                 "connect", "--name", name, "--port", str(self.port)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True,
            )

        first = start("Игорь")
        second = start("Никита")
        try:
            self.assertIn("Connected", first.stdout.readline())
            self.assertIn("Chat is active", first.stdout.readline())
            self.assertIn("Connected", second.stdout.readline())
            self.assertIn("Chat is active", second.stdout.readline())
            received = threading.Event()
            received_lines = []

            def watch_second():
                for line in second.stdout:
                    received_lines.append(line)
                    if "Игорь: Привет" in line:
                        received.set()
                        break

            watcher = threading.Thread(target=watch_second, daemon=True)
            watcher.start()
            first.stdin.write("Привет\n")
            first.stdin.flush()
            self.assertTrue(received.wait(timeout=3))
            watcher.join(timeout=1)
            second.stdin.write("/quit\n")
            second.stdin.flush()
            first.stdin.write("/quit\n")
            first.stdin.flush()
            second_output, second_error = second.communicate(timeout=3)
            first_output, first_error = first.communicate(timeout=3)
            self.assertEqual(second.returncode, 0, second_error)
            self.assertEqual(first.returncode, 0, first_error)
            self.assertIn("Игорь: Привет", "".join(received_lines) + second_output)
            self.assertIn("Channel bit errors:", first_output)
        finally:
            for client in (first, second):
                if client.poll() is None:
                    client.kill()
                    client.wait(timeout=3)
                for pipe in (client.stdin, client.stdout, client.stderr):
                    if pipe is not None and not pipe.closed:
                        pipe.close()

    def test_optional_history_persists_across_server_restarts(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "history.sqlite3"
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]

            def launch():
                server = subprocess.Popen(
                    [sys.executable, "-u", str(ROOT / "channel_lab.py"),
                     "server", "--port", str(port),
                     "--history-db", str(database)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                for _ in range(50):
                    try:
                        with socket.create_connection(("127.0.0.1", port), 1):
                            return server
                    except OSError:
                        time.sleep(0.1)
                server.terminate()
                self.fail("History server did not start")

            history_server = launch()
            try:
                with socket.create_connection(("127.0.0.1", port), 2) as first:
                    first.settimeout(2)
                    send_frame(first, {"type": "join", "name": "Игорь"})
                    self.assertEqual(recv_frame(first)["type"], "joined")
                    recv_frame(first)  # Join notice.
                    send_frame(first, {"type": "chat", "scheme": "none",
                                       "bits": to_bits("Сохранено")})
                    self.assertEqual(recv_frame(first)["message"], "Сохранено")
            finally:
                history_server.terminate()
                history_server.wait(timeout=3)

            history_server = launch()
            try:
                with socket.create_connection(("127.0.0.1", port), 2) as second:
                    second.settimeout(2)
                    send_frame(second, {"type": "join", "name": "Никита"})
                    self.assertEqual(recv_frame(second)["type"], "joined")
                    event = recv_frame(second)
                    self.assertEqual(event["type"], "history")
                    self.assertEqual(event["name"], "Игорь")
                    self.assertEqual(event["message"], "Сохранено")
                with closing(sqlite3.connect(database)) as storage:
                    self.assertEqual(storage.execute(
                        "SELECT COUNT(*) FROM messages").fetchone()[0], 1)
            finally:
                history_server.terminate()
                history_server.wait(timeout=3)


class BroadcastTest(unittest.TestCase):
    def test_full_outbox_disconnects_only_that_client(self):
        class FakeSocket:
            def __init__(self):
                self.shutdown_called = False

            def shutdown(self, how):
                self.shutdown_called = True

        connection = FakeSocket()
        slow = ChatClient(connection, "slow")
        for number in range(MAX_PENDING_EVENTS + 1):
            slow.enqueue({"type": "notice", "message": str(number)})
        self.assertTrue(slow.closed.is_set())
        self.assertTrue(connection.shutdown_called)

    def test_slow_reader_does_not_block_other_participants(self):
        class FakeSocket:
            def __init__(self, blocked=False):
                self.blocked = blocked
                self.released = threading.Event()
                self.sent = threading.Event()

            def sendall(self, data):
                if self.blocked:
                    self.released.wait(timeout=2)
                self.sent.set()

            def shutdown(self, how):
                self.released.set()

        room = ChatRoom()
        slow_socket = FakeSocket(blocked=True)
        fast_socket = FakeSocket()
        slow = ChatClient(slow_socket, "slow")
        fast = ChatClient(fast_socket, "fast")
        with room.lock:
            room.clients[slow_socket] = slow
            room.clients[fast_socket] = fast
        slow.start()
        fast.start()
        try:
            started = time.monotonic()
            room.broadcast({"type": "notice", "message": "hello"})
            self.assertLess(time.monotonic() - started, 0.5)
            self.assertTrue(fast_socket.sent.wait(timeout=1))
        finally:
            room.leave(slow_socket)
            room.leave(fast_socket)


if __name__ == "__main__":
    unittest.main()
