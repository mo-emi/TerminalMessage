"""Verify the CLI's encrypted client path with a local trusted TLS endpoint."""

import os
import select
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from channel_lab import corrupt, encode, receive, recv_frame, send_frame, to_bits


ROOT = Path(__file__).resolve().parents[1]


class TlsClientTest(unittest.TestCase):
    @staticmethod
    def make_certificate(directory):
        cert = Path(directory) / "cert.pem"
        key = Path(directory) / "key.pem"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048",
             "-nodes", "-days", "1", "-subj", "/CN=localhost",
             "-addext", "subjectAltName=DNS:localhost",
             "-keyout", str(key), "-out", str(cert)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(cert), str(key))
        return cert, context

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL command is unavailable")
    def test_send_verifies_certificate_and_transfers_message(self):
        with tempfile.TemporaryDirectory() as directory:
            cert, context = self.make_certificate(directory)
            errors = []
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(1)
                port = listener.getsockname()[1]

                def serve_once():
                    try:
                        connection, _ = listener.accept()
                        with context.wrap_socket(connection, server_side=True) as sock:
                            send_frame(sock, receive(recv_frame(sock)))
                    except Exception as exc:
                        errors.append(exc)

                thread = threading.Thread(target=serve_once, daemon=True)
                thread.start()
                environment = os.environ.copy()
                environment["SSL_CERT_FILE"] = str(cert)
                result = subprocess.run(
                    [sys.executable, str(ROOT / "channel_lab.py"), "send",
                     "Привет", "--host", "localhost", "--port", str(port),
                     "--tls", "--scheme", "repeat3"],
                    env=environment, capture_output=True, text=True, timeout=10,
                )
                thread.join(timeout=3)
            self.assertFalse(thread.is_alive())
            self.assertFalse(errors, errors)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Received:   Привет", result.stdout)
            self.assertIn("Result bit errors:  0/96", result.stdout)

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL command is unavailable")
    def test_tls_rejects_wrong_server_name(self):
        with tempfile.TemporaryDirectory() as directory:
            cert, context = self.make_certificate(directory)
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(1)
                port = listener.getsockname()[1]

                def handshake():
                    connection, _ = listener.accept()
                    try:
                        with context.wrap_socket(connection, server_side=True):
                            pass
                    except ssl.SSLError:
                        pass

                thread = threading.Thread(target=handshake, daemon=True)
                thread.start()
                environment = os.environ.copy()
                environment["SSL_CERT_FILE"] = str(cert)
                result = subprocess.run(
                    [sys.executable, str(ROOT / "channel_lab.py"), "send",
                     "Привет", "--host", "127.0.0.1", "--port", str(port),
                     "--tls"], env=environment, capture_output=True,
                    text=True, timeout=10,
                )
                thread.join(timeout=3)
            self.assertFalse(thread.is_alive())
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("certificate verify failed", result.stderr)

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL command is unavailable")
    def test_two_clients_chat_through_local_tls_terminator_with_invite(self):
        """Exercise the same TLS-termination topology used by Funnel, locally."""
        with tempfile.TemporaryDirectory() as directory:
            cert, server_context = self.make_certificate(directory)
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                backend_port = probe.getsockname()[1]
            backend = subprocess.Popen(
                [sys.executable, "-u", str(ROOT / "channel_lab.py"), "server",
                 "--port", str(backend_port), "--invite"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            listener = socket.socket()
            clients = []
            workers = []
            try:
                self.assertIn("Listening", backend.stdout.readline())
                invite = backend.stdout.readline().removeprefix("Invite code: ").strip()
                listener.bind(("127.0.0.1", 0))
                listener.listen(2)
                tls_port = listener.getsockname()[1]

                def forward(front, back):
                    try:
                        with front, back:
                            while True:
                                readable, _, _ = select.select([front, back], [], [], 2)
                                if not readable:
                                    continue
                                for source in readable:
                                    data = source.recv(65536)
                                    if not data:
                                        return
                                    (back if source is front else front).sendall(data)
                    except OSError:
                        pass

                def accept_two():
                    for _ in range(2):
                        raw, _ = listener.accept()
                        front = server_context.wrap_socket(raw, server_side=True)
                        back = socket.create_connection(("127.0.0.1", backend_port), 2)
                        worker = threading.Thread(target=forward, args=(front, back),
                                                  daemon=True)
                        workers.append(worker)
                        worker.start()

                acceptor = threading.Thread(target=accept_two, daemon=True)
                acceptor.start()
                client_context = ssl.create_default_context(cafile=str(cert))
                for name in ("Игорь", "Никита"):
                    raw = socket.create_connection(("127.0.0.1", tls_port), 2)
                    client = client_context.wrap_socket(raw, server_hostname="localhost")
                    client.settimeout(2)
                    clients.append(client)
                    send_frame(client, {"type": "join", "name": name,
                                        "invite": invite})
                    self.assertEqual(recv_frame(client)["type"], "joined")
                    recv_frame(client)  # Own join notice.
                recv_frame(clients[0])  # Second user's join notice.
                original = to_bits("Привет")
                damaged = corrupt(encode(original, "repeat3"), "every-fourth")
                send_frame(clients[0], {"type": "chat", "scheme": "repeat3",
                                        "bits": damaged})
                for client in clients:
                    event = recv_frame(client)
                    self.assertEqual(event["name"], "Игорь")
                    self.assertEqual(event["message"], "Привет")
                acceptor.join(timeout=2)
                self.assertFalse(acceptor.is_alive())
            finally:
                for client in clients:
                    client.close()
                listener.close()
                backend.terminate()
                backend.wait(timeout=3)
                backend.stdout.close()
                backend.stderr.close()
                for worker in workers:
                    worker.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
