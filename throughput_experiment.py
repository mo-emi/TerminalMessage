"""Measure application-level goodput over a real localhost TCP connection.

Each trial includes encoding, the modeled channel, TCP connection setup,
server-side decoding, and the response. Results depend on this computer's
load; the CSV records raw trials so they can be inspected and repeated.
"""

import argparse
import csv
import platform
import random
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path

from channel_lab import (corrupt, differences, encode, recv_frame, send_frame,
                         to_bits)


ROOT = Path(__file__).resolve().parent


def start_server():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    process = subprocess.Popen(
        [sys.executable, "-u", str(ROOT / "channel_lab.py"),
         "server", "--port", str(port)],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
    )
    for _ in range(50):
        if process.poll() is not None:
            raise RuntimeError("Benchmark server exited before it was ready")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return process, port
        except OSError:
            time.sleep(0.1)
    process.terminate()
    process.wait(timeout=3)
    raise RuntimeError("Benchmark server did not start")


def trial(source, scheme, noise, port):
    started = time.perf_counter()
    encoded = encode(source, scheme)
    damaged = corrupt(encoded, noise, burst_start=1, burst_length=8)
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.settimeout(10)
        send_frame(sock, {"scheme": scheme, "bits": damaged})
        result = recv_frame(sock)
    elapsed = time.perf_counter() - started
    if "error" in result:
        raise RuntimeError(result["error"])
    result_errors = differences(source, result["restored_bits"])
    correct_bits = len(source) - result_errors
    return {
        "scheme": scheme,
        "noise": noise,
        "source_bits": len(source),
        "channel_bits": len(encoded),
        "channel_errors": differences(encoded, damaged),
        "result_errors": result_errors,
        "elapsed_ms": f"{elapsed * 1000:.3f}",
        "correct_bit_goodput_bps": f"{correct_bits / elapsed:.1f}",
        "error_free_payload_goodput_bps": f"{len(source) / elapsed if result_errors == 0 else 0:.1f}",
    }


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def run(output_dir, runs, repeats):
    if runs < 1 or repeats < 1:
        raise ValueError("Runs and repeats must be positive")
    source = to_bits("Привет!" * repeats)
    cases = [(scheme, noise) for scheme in
             ("none", "repeat3", "repeat3-interleaved")
             for noise in ("none", "every-fourth", "burst")]
    if len(encode(source, "repeat3")) > 800_000:
        raise ValueError("Message is too long for the protocol frame")
    server, port = start_server()
    rows = []
    try:
        generator = random.Random(21)
        for index in range(runs):
            order = cases.copy()
            generator.shuffle(order)
            for scheme, noise in order:
                rows.append({"run": index + 1,
                             **trial(source, scheme, noise, port)})
    finally:
        server.terminate()
        try:
            server.wait(timeout=3)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=3)
        server.stderr.close()

    summary = []
    for scheme, noise in cases:
        group = [row for row in rows if row["scheme"] == scheme
                 and row["noise"] == noise]
        summary.append({
            "scheme": scheme,
            "noise": noise,
            "runs": len(group),
            "source_bits": len(source),
            "channel_bits": group[0]["channel_bits"],
            "code_rate": f"{len(source) / group[0]['channel_bits']:.3f}",
            "median_elapsed_ms": f"{statistics.median(float(row['elapsed_ms']) for row in group):.3f}",
            "median_correct_bit_goodput_bps": f"{statistics.median(float(row['correct_bit_goodput_bps']) for row in group):.1f}",
            "median_error_free_payload_goodput_bps": f"{statistics.median(float(row['error_free_payload_goodput_bps']) for row in group):.1f}",
            "mean_result_ber": f"{statistics.mean(row['result_errors'] / len(source) for row in group):.6f}",
            "error_free_runs": sum(row["result_errors"] == 0 for row in group),
            "python": platform.python_version(),
            "platform": platform.system(),
            "machine": platform.machine(),
        })
    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "throughput_trials.csv", rows)
    write_csv(output_dir / "throughput_summary.csv", summary)
    print(f"Wrote {len(rows)} trials and {len(summary)} summary rows to {output_dir}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--repeats", type=int, default=500)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    try:
        run(args.output_dir, args.runs, args.repeats)
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"Error: {exc}\n")
