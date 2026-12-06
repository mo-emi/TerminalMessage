"""Small TCP laboratory for a binary channel with controlled errors."""

import argparse
import getpass
import json
import os
import queue
import random
import secrets
import shutil
import socket
import sqlite3
import ssl
import struct
import subprocess
import sys
import threading
from pathlib import Path


MAX_FRAME = 1_000_000
MAX_MESSAGE_BYTES = 8_192
MAX_CONNECTIONS = 64
MAX_PENDING_EVENTS = 32
SOCKET_IO_TIMEOUT = 10
INTERLEAVE_BITS = 8
SCHEMES = ("none", "repeat3", "repeat3-interleaved")


def to_bits(message):
    return "".join(f"{byte:08b}" for byte in message.encode("utf-8"))


def validate_message_size(message):
    size = len(message.encode("utf-8"))
    if not 1 <= size <= MAX_MESSAGE_BYTES:
        raise ValueError(f"Message must contain 1 to {MAX_MESSAGE_BYTES} UTF-8 bytes")


def from_bits(bits):
    if len(bits) % 8:
        raise ValueError("Bit length is not a multiple of eight")
    raw = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))
    return raw.decode("utf-8", errors="replace")


def encode(bits, scheme):
    if scheme == "none":
        return bits
    if scheme == "repeat3":
        return "".join(bit * 3 for bit in bits)
    if scheme == "repeat3-interleaved":
        return "".join(bits[start:start + INTERLEAVE_BITS] * 3
                       for start in range(0, len(bits), INTERLEAVE_BITS))
    raise ValueError("Unknown coding scheme")


def decode(bits, scheme):
    if scheme == "none":
        return bits
    if scheme not in SCHEMES:
        raise ValueError("Unknown coding scheme")
    if len(bits) % 3:
        raise ValueError("Repeated bit stream has invalid length")
    if scheme == "repeat3-interleaved":
        restored = []
        for start in range(0, len(bits), 3 * INTERLEAVE_BITS):
            block = bits[start:start + 3 * INTERLEAVE_BITS]
            width = len(block) // 3
            restored.extend(
                "1" if sum(block[i + copy * width] == "1"
                           for copy in range(3)) >= 2 else "0"
                for i in range(width)
            )
        return "".join(restored)
    return "".join("1" if bits[i:i + 3].count("1") >= 2 else "0"
                   for i in range(0, len(bits), 3))


def form_signal(bits):
    """Map coded bits to ideal two-level NRZ symbols: 0 -> -1, 1 -> +1."""
    if set(bits) - {"0", "1"}:
        raise ValueError("Signal can contain only binary digits")
    return [-1 if bit == "0" else 1 for bit in bits]


def demodulate(symbols):
    """Recover bits from the signs of ideal two-level symbols."""
    return "".join("1" if symbol > 0 else "0" for symbol in symbols)


def corrupt(bits, noise, burst_start=1, burst_length=2,
            flip_probability=0.1, seed=None):
    data = form_signal(bits)
    if noise == "none":
        positions = ()
    elif noise == "every-fourth":
        positions = range(3, len(data), 4)
    elif noise == "burst":
        if burst_start < 1 or burst_length < 1:
            raise ValueError("Burst start and length must be positive")
        if burst_start > len(data):
            raise ValueError("Burst start exceeds the encoded message length")
        positions = range(burst_start - 1,
                          min(len(data), burst_start - 1 + burst_length))
    elif noise == "random":
        if not 0 <= flip_probability <= 1:
            raise ValueError("Flip probability must be between zero and one")
        generator = random.Random(seed)
        positions = (i for i in range(len(data))
                     if generator.random() < flip_probability)
    else:
        raise ValueError("Unknown noise model")
    for position in positions:
        data[position] = -data[position]
    return demodulate(data)


def differences(left, right):
    if len(left) != len(right):
        raise ValueError("Cannot compare streams of different lengths")
    return sum(a != b for a, b in zip(left, right))


def send_frame(sock, value):
    payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
    if len(payload) > MAX_FRAME:
        raise ValueError("Frame is too large")
    sock.sendall(struct.pack("!I", len(payload)) + payload)


def read_exact(sock, count, allow_idle_timeout=False):
    chunks = bytearray()
    while len(chunks) < count:
        try:
            part = sock.recv(count - len(chunks))
        except socket.timeout:
            if allow_idle_timeout and not chunks:
                continue
            raise
        if not part:
            raise ConnectionError("Connection closed before frame was complete")
        chunks.extend(part)
    return bytes(chunks)


def recv_frame(sock, allow_idle_timeout=False):
    size = struct.unpack("!I", read_exact(sock, 4, allow_idle_timeout))[0]
    if size > MAX_FRAME:
        raise ValueError("Frame is too large")
    return json.loads(read_exact(sock, size).decode("utf-8"))


def receive(request):
    scheme = request["scheme"]
    bits = request["bits"]
    if scheme not in SCHEMES or not isinstance(bits, str):
        raise ValueError("Invalid scheme or bit stream")
    if len(bits) > MAX_FRAME or set(bits) - {"0", "1"}:
        raise ValueError("Bit stream must contain only zeroes and ones")
    restored = decode(bits, scheme)
    if not 1 <= len(restored) // 8 <= MAX_MESSAGE_BYTES:
        raise ValueError(f"Message must contain 1 to {MAX_MESSAGE_BYTES} UTF-8 bytes")
    message = from_bits(restored)
    if not message.isprintable():
        raise ValueError("Message must not contain control characters")
    return {"message": message, "restored_bits": restored}


def verify_invite(request, invite_code):
    if invite_code is not None:
        supplied = request.get("invite")
        if not isinstance(supplied, str) or not secrets.compare_digest(
                supplied, invite_code):
            raise ValueError("Invalid invite code")


def open_connection(args):
    connection = socket.create_connection((args.host, args.port), timeout=10)
    if args.tls:
        try:
            connection = ssl.create_default_context().wrap_socket(
                connection, server_hostname=args.host)
        except Exception:
            connection.close()
            raise
    return connection


def ask_invite(args):
    return getpass.getpass("Invite code: ") if args.invite else None


def warn_coding_choice(scheme, noise):
    if scheme == "repeat3-interleaved" and noise == "every-fourth":
        print("Внимание: перемежение совпадает с периодом помехи "
              "every-fourth; ошибки сохранятся.", flush=True)


class ChatClient:
    """Write events without making other participants wait for a slow socket."""

    def __init__(self, connection, name):
        self.connection = connection
        self.name = name
        self.outbox = queue.Queue(maxsize=MAX_PENDING_EVENTS)
        self.closed = threading.Event()
        self.writer = threading.Thread(target=self.write_events, daemon=True)

    def start(self):
        self.writer.start()

    def enqueue(self, event, receipt=None):
        if self.closed.is_set():
            return
        try:
            self.outbox.put_nowait((event, receipt))
        except queue.Full:
            self.close()

    def write_events(self):
        while not self.closed.is_set():
            try:
                event, receipt = self.outbox.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                send_frame(self.connection, event)
                if receipt is not None:
                    receipt.set()
            except (OSError, ValueError):
                self.close()
                break

    def close(self):
        if not self.closed.is_set():
            self.closed.set()
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class ChatRoom:
    """Keep membership and event ordering consistent across participants."""

    def __init__(self):
        self.clients = {}
        self.lock = threading.Lock()

    def join(self, connection, name, store=None):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 32:
            raise ValueError("Name must contain 1 to 32 characters")
        name = name.strip()
        if not name.isprintable():
            raise ValueError("Name must not contain control characters")
        with self.lock:
            if any(client.name == name for client in self.clients.values()):
                raise ValueError("This name is already in use")
            client = ChatClient(connection, name)
            client.enqueue({"type": "joined", "name": name})
            if store is not None:
                for sender, message, scheme, created_at in store.recent():
                    client.enqueue({"type": "history", "name": sender,
                                    "message": message, "scheme": scheme,
                                    "created_at": created_at})
            self.clients[connection] = client
            try:
                client.start()
            except RuntimeError:
                self.clients.pop(connection, None)
                client.close()
                raise
        return name

    def leave(self, connection):
        with self.lock:
            client = self.clients.pop(connection, None)
        if client is not None:
            client.close()

    def send_to(self, connection, event, confirm=False):
        with self.lock:
            client = self.clients.get(connection)
            if client is not None:
                receipt = threading.Event() if confirm else None
                client.enqueue(event, receipt)
                return receipt
        return None

    def broadcast(self, event):
        with self.lock:
            for client in self.clients.values():
                client.enqueue(event)

    def broadcast_message(self, name, message, scheme, store=None):
        with self.lock:
            if store is not None:
                store.save(name, message, scheme)
            event = {"type": "message", "name": name, "message": message,
                     "scheme": scheme}
            for client in self.clients.values():
                client.enqueue(event)


class ChatStore:
    """Optional persistent history for the single shared chat room."""

    def __init__(self, path):
        self.path = Path(path)
        self.connection = sqlite3.connect(self.path, check_same_thread=False)
        self.lock = threading.Lock()
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS messages ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "sender TEXT NOT NULL, message TEXT NOT NULL, "
            "scheme TEXT NOT NULL, "
            "created_at TEXT NOT NULL DEFAULT "
            "(strftime('%Y-%m-%dT%H:%M:%SZ', 'now')))"
        )
        self.connection.commit()

    def save(self, sender, message, scheme):
        with self.lock:
            self.connection.execute(
                "INSERT INTO messages (sender, message, scheme) VALUES (?, ?, ?)",
                (sender, message, scheme),
            )
            self.connection.commit()

    def recent(self, limit=20):
        with self.lock:
            rows = self.connection.execute(
                "SELECT sender, message, scheme, created_at FROM messages "
                "ORDER BY id DESC LIMIT ?", (limit,),
            ).fetchall()
        return list(reversed(rows))

    def close(self):
        with self.lock:
            self.connection.close()


def handle_connection(connection, address, room, invite_code, store=None):
    with connection:
        connection.settimeout(SOCKET_IO_TIMEOUT)
        joined = False
        try:
            request = recv_frame(connection)
            if not isinstance(request, dict):
                raise ValueError("Expected a request object")
            if request.get("type") == "health":
                send_frame(connection, {"type": "health", "service": "channel-lab",
                                        "invite_required": invite_code is not None})
                return
            verify_invite(request, invite_code)
            if request.get("type") != "join":
                result = receive(request)
                print(f"From {address[0]}: {result['message']!r}", flush=True)
                send_frame(connection, result)
                return

            name = room.join(connection, request.get("name"), store)
            joined = True
            print(f"Chat joined: {name} from {address[0]}", flush=True)
            room.broadcast({"type": "notice", "message": f"{name} joined"})
            while True:
                request = recv_frame(connection, allow_idle_timeout=True)
                if not isinstance(request, dict):
                    raise ValueError("Expected a request object")
                if request.get("type") != "chat":
                    raise ValueError("Expected a chat message")
                result = receive(request)
                room.broadcast_message(name, result["message"],
                                       request["scheme"], store)
        except (ValueError, KeyError, TypeError, UnicodeError, RuntimeError,
                ConnectionError, OSError, sqlite3.Error,
                json.JSONDecodeError) as exc:
            # A clean disconnect is normal in an interactive chat.
            if not (joined and isinstance(exc, ConnectionError)):
                try:
                    if joined:
                        receipt = room.send_to(
                            connection, {"type": "error", "error": str(exc)},
                            confirm=True)
                        if receipt is not None:
                            receipt.wait(timeout=1)
                    else:
                        send_frame(connection, {"error": str(exc)})
                except OSError:
                    pass
        finally:
            if joined:
                room.leave(connection)
                room.broadcast({"type": "notice", "message": f"{name} left"})
                print(f"Chat left: {name}", flush=True)


def run_server(host, port, private=False, history_db=None):
    room = ChatRoom()
    invite_code = secrets.token_urlsafe(16) if private else None
    slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
    store = ChatStore(history_db) if history_db is not None else None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind((host, port))
            server.listen()
            print(f"Listening on {host}:{port}", flush=True)
            if invite_code is not None:
                print(f"Invite code: {invite_code}", flush=True)
            else:
                print("Invite code: disabled (use --invite for a private chat).",
                      flush=True)
            print("TLS: local TCP is unencrypted; Funnel terminates TLS for remote clients.",
                  flush=True)
            print("Funnel: managed separately; run 'channel-lab funnel' in a second terminal.",
                  flush=True)
            if store is not None:
                print(f"History database: {store.path}", flush=True)
            while True:
                connection, address = server.accept()
                if not slots.acquire(blocking=False):
                    connection.close()
                    continue

                def worker(sock, peer):
                    try:
                        handle_connection(sock, peer, room, invite_code, store)
                    finally:
                        slots.release()

                try:
                    threading.Thread(target=worker, args=(connection, address),
                                     daemon=True).start()
                except RuntimeError:
                    slots.release()
                    connection.close()
    finally:
        if store is not None:
            store.close()


def run_client(args):
    warn_coding_choice(args.scheme, args.noise)
    validate_message_size(args.message)
    source = to_bits(args.message)
    encoded = encode(source, args.scheme)
    damaged = corrupt(encoded, args.noise, args.burst_start, args.burst_length,
                      args.flip_probability, args.seed)
    invite_code = ask_invite(args)
    with open_connection(args) as sock:
        sock.settimeout(SOCKET_IO_TIMEOUT)
        send_frame(sock, {"scheme": args.scheme, "bits": damaged,
                          "invite": invite_code})
        result = recv_frame(sock)
    if "error" in result:
        raise ValueError(result["error"])
    restored = result["restored_bits"]
    print(f"Sent:       {args.message}")
    print(f"Received:   {result['message']}")
    print(f"Scheme:     {args.scheme}")
    print(f"Noise:      {args.noise}")
    if args.noise == "random":
        print(f"Flip probability: {args.flip_probability}; seed: {args.seed}")
    print(f"Channel bit errors: {differences(encoded, damaged)}/{len(encoded)}")
    print(f"Channel BER:        {differences(encoded, damaged) / len(encoded):.6f}")
    print(f"Result bit errors:  {differences(source, restored)}/{len(source)}")
    print(f"Result BER:         {differences(source, restored) / len(source):.6f}")
    print(f"Fully restored:     {'yes' if source == restored else 'no'}")
    print(f"Redundancy factor:  {len(encoded) / len(source):.1f}x")
    print(f"Useful bit rate:    {len(source) / len(encoded):.3f}")


def run_chat(args):
    warn_coding_choice(args.scheme, args.noise)
    invite_code = ask_invite(args)
    with open_connection(args) as sock:
        sock.settimeout(SOCKET_IO_TIMEOUT)
        send_frame(sock, {"type": "join", "name": args.name,
                          "invite": invite_code})
        response = recv_frame(sock)
        if "error" in response:
            raise ValueError(response["error"])
        if response.get("type") != "joined":
            raise ValueError("Server did not accept the chat connection")
        finished = threading.Event()
        inputs = queue.Queue()

        def read_messages():
            try:
                while not finished.is_set():
                    event = recv_frame(sock, allow_idle_timeout=True)
                    if event.get("type") == "message":
                        print(f"\n{event['name']}: {event['message']}", flush=True)
                    elif event.get("type") == "history":
                        print(f"\n[history {event['created_at']}] "
                              f"{event['name']}: {event['message']}",
                              flush=True)
                    elif event.get("type") == "notice":
                        print(f"\n[{event['message']}]", flush=True)
                    elif event.get("type") == "error":
                        print(f"\nServer error: {event['error']}", flush=True)
            except (ConnectionError, OSError, ValueError) as exc:
                if not finished.is_set():
                    print(f"\nChat disconnected: {exc}", flush=True)
            finally:
                finished.set()

        reader = threading.Thread(target=read_messages, daemon=True)

        def read_input():
            while not finished.is_set():
                try:
                    inputs.put(input("> "))
                except EOFError:
                    inputs.put(None)
                    break

        print(f"Connected to {args.host}:{args.port} as {response['name']}.",
              flush=True)
        print("Chat is active. Type a message, or /quit to leave.",
              flush=True)
        reader.start()
        threading.Thread(target=read_input, daemon=True).start()
        try:
            while not finished.is_set():
                try:
                    message = inputs.get(timeout=0.25)
                except queue.Empty:
                    continue
                if message is None:
                    break
                if message.strip() == "/quit":
                    break
                if not message:
                    continue
                try:
                    validate_message_size(message)
                except ValueError as exc:
                    print(f"Input error: {exc}", flush=True)
                    continue
                source = to_bits(message)
                encoded = encode(source, args.scheme)
                damaged = corrupt(encoded, args.noise, args.burst_start,
                                  args.burst_length, args.flip_probability,
                                  args.seed)
                send_frame(sock, {"type": "chat", "scheme": args.scheme,
                                  "bits": damaged})
                channel_errors = differences(encoded, damaged)
                print(f"Channel bit errors: {channel_errors}/{len(encoded)} "
                      f"(BER {channel_errors / len(encoded):.6f})")
        except KeyboardInterrupt:
            pass
        finally:
            finished.set()
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            reader.join(timeout=1)


def find_tailscale_executable():
    executable = shutil.which("tailscale")
    if executable or sys.platform != "win32":
        return executable
    for folder in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if folder:
            candidate = Path(folder) / "Tailscale" / "tailscale.exe"
            if candidate.is_file():
                return str(candidate)
    return None


def run_doctor(args):
    """Check local prerequisites without changing Tailscale or firewall state."""
    try:
        with socket.create_connection((args.host, args.port), timeout=2):
            print(f"TCP {args.host}:{args.port}: порт доступен.")
    except OSError as exc:
        print(f"TCP {args.host}:{args.port}: нет соединения ({exc}).")
        print("Запустите сервер и проверьте адрес и порт.")

    tailscale = find_tailscale_executable()
    if tailscale is None:
        print("Tailscale: команда не найдена. Для внешнего доступа установите Tailscale на сервере.")
        return
    try:
        result = subprocess.run([tailscale, "status", "--json"],
                                capture_output=True, text=True, timeout=5)
        if result.returncode != 0:
            print("Tailscale: статус недоступен. Проверьте службу tailscaled.")
            return
        status = json.loads(result.stdout)
        state = status.get("BackendState", "неизвестно")
        print(f"Tailscale: {state}.")
        if state == "Running":
            addresses = status.get("TailscaleIPs") or []
            if addresses:
                print(f"Адрес устройства в Tailscale: {addresses[0]}")
            dns_name = (status.get("Self") or {}).get("DNSName", "").rstrip(".")
            if dns_name:
                print(f"Публичное имя устройства: {dns_name}")
            funnel = subprocess.run([tailscale, "funnel", "status"],
                                    capture_output=True, text=True, timeout=5)
            if funnel.returncode == 0 and funnel.stdout.strip():
                print("Funnel status (по данным Tailscale):")
                print(funnel.stdout.strip())
            else:
                print("Funnel: нет подтверждённого активного адреса; "
                      "проверьте 'tailscale funnel status'.")
        elif state == "NeedsLogin":
            if sys.platform == "win32":
                print("Компьютер ещё не вошёл в Tailscale. Откройте значок Tailscale")
                print("в области уведомлений Windows и выберите Log in.")
            else:
                print("Компьютер ещё не вошёл в Tailscale. Выполните sudo tailscale up,")
                print("откройте текущую ссылку из tailscale status и завершите вход.")
        else:
            print("Проверьте tailscale status перед включением Funnel.")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        print("Tailscale: не удалось прочитать статус. Проверьте tailscale status вручную.")


def run_funnel(port, external_port=443):
    """Publish an already running loopback chat through Tailscale's TLS terminator."""
    tailscale = find_tailscale_executable()
    if tailscale is None:
        raise ValueError("Tailscale не найден. Установите его на компьютере-сервере.")
    try:
        status_result = subprocess.run([tailscale, "status", "--json"],
                                       capture_output=True, text=True, timeout=5)
        if status_result.returncode != 0:
            raise ValueError("Не удалось связаться с Tailscale. "
                             "Проверьте 'tailscale status'.")
        status = json.loads(status_result.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        raise ValueError("Не удалось проверить Tailscale. "
                         "Проверьте 'tailscale status'.") from exc
    if status.get("BackendState") != "Running":
        if sys.platform == "win32":
            raise ValueError("Tailscale ещё не подключён. Войдите через значок Tailscale "
                             "в области уведомлений Windows и проверьте 'tailscale status'.")
        raise ValueError("Tailscale ещё не подключён. Выполните 'sudo tailscale up', "
                         "завершите вход и проверьте 'tailscale status'.")
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2) as connection:
            connection.settimeout(2)
            send_frame(connection, {"type": "health"})
            health = recv_frame(connection)
    except (OSError, ValueError, ConnectionError, json.JSONDecodeError) as exc:
        raise ValueError(f"Сервер на 127.0.0.1:{port} недоступен. "
                         "Сначала запустите 'channel-lab server --invite'.") from exc
    if not isinstance(health, dict) or health.get("service") != "channel-lab":
        raise ValueError("Указанный порт занят другой программой; Funnel не включён.")
    if not health.get("invite_required"):
        raise ValueError("На сервере не включён код приглашения. "
                         "Перезапустите его с 'channel-lab server --invite'.")
    if sys.platform == "win32":
        command = [tailscale, "funnel", f"--tls-terminated-tcp={external_port}",
                   f"tcp://127.0.0.1:{port}"]
    else:
        sudo = shutil.which("sudo")
        if sudo is None:
            raise ValueError("Команда sudo не найдена; запустите Tailscale Funnel вручную.")
        command = [sudo, tailscale, "funnel", f"--tls-terminated-tcp={external_port}",
                   f"tcp://127.0.0.1:{port}"]
    dns_name = (status.get("Self") or {}).get("DNSName", "").rstrip(".")
    print(f"Локальный сервер: 127.0.0.1:{port}", flush=True)
    print("TLS: включён на публичном входе; сертификат проверяется клиентом.",
          flush=True)
    print("Funnel: запуск; дождитесь строки 'Available on the internet' от Tailscale.",
          flush=True)
    if dns_name:
        print(f"Ожидаемое публичное имя: {dns_name}:{external_port}", flush=True)
        print(f"Команда для друга после подтверждения Funnel: channel-lab connect "
              f"{dns_name} --port {external_port} --tls --invite --name Никита",
              flush=True)
    try:
        result = subprocess.run(command)
    except OSError as exc:
        raise ValueError(f"Не удалось запустить Funnel: {exc}") from exc
    if result.returncode != 0:
        raise ValueError("Funnel не запустился. Посмотрите сообщение Tailscale выше "
                         "и проверьте 'tailscale funnel status'.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    server = sub.add_parser("server")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=9000)
    server.add_argument("--invite", action="store_true",
                        help="Require a new invite code, printed at startup")
    server.add_argument("--history-db", type=Path,
                        help="Store chat messages in a SQLite database and replay the last 20")
    client = sub.add_parser("send")
    client.add_argument("message")
    client.add_argument("--host", default="127.0.0.1")
    client.add_argument("--port", type=int, default=9000)
    client.add_argument("--tls", action="store_true",
                        help="Verify and encrypt a remote connection")
    client.add_argument("--invite", action="store_true",
                        help="Prompt for the server's invite code")
    client.add_argument("--scheme", choices=SCHEMES, default="repeat3")
    client.add_argument("--noise", choices=("none", "every-fourth", "burst", "random"),
                        default="every-fourth")
    client.add_argument("--burst-start", type=int, default=1)
    client.add_argument("--burst-length", type=int, default=2)
    client.add_argument("--flip-probability", type=float, default=0.1)
    client.add_argument("--seed", type=int)
    chat = sub.add_parser("connect", aliases=("chat",),
                          help="Connect to a shared chat room")
    chat.add_argument("host", nargs="?", default="127.0.0.1",
                      help="Server address (default: this computer)")
    chat.add_argument("--name", required=True)
    chat.add_argument("--port", type=int, default=9000)
    chat.add_argument("--tls", action="store_true",
                      help="Verify and encrypt a remote connection")
    chat.add_argument("--invite", action="store_true",
                      help="Prompt for the server's invite code")
    chat.add_argument("--scheme", choices=SCHEMES, default="repeat3")
    chat.add_argument("--noise", choices=("none", "every-fourth", "burst", "random"),
                      default="every-fourth")
    chat.add_argument("--burst-start", type=int, default=1)
    chat.add_argument("--burst-length", type=int, default=2)
    chat.add_argument("--flip-probability", type=float, default=0.1)
    chat.add_argument("--seed", type=int)
    doctor = sub.add_parser("doctor", help="Check TCP and Tailscale status")
    doctor.add_argument("--host", default="127.0.0.1")
    doctor.add_argument("--port", type=int, default=9000)
    funnel = sub.add_parser("funnel", help="Publish a running local server via Tailscale")
    funnel.add_argument("--port", type=int, default=9000,
                        help="Local server port (default: 9000)")
    funnel.add_argument("--external-port", type=int, choices=(443, 8443, 10000),
                        default=443, help="Public TLS port (default: 443)")
    args = parser.parse_args()
    if args.port < 1 or args.port > 65535:
        parser.error("Port must be between 1 and 65535")
    try:
        if args.command == "server":
            run_server(args.host, args.port, args.invite, args.history_db)
        elif args.command == "send":
            run_client(args)
        elif args.command == "doctor":
            run_doctor(args)
        elif args.command == "funnel":
            run_funnel(args.port, args.external_port)
        else:
            run_chat(args)
    except (ValueError, ConnectionError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"Error: {exc}\n")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
