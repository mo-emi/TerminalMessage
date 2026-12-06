"""Reproducible random bit-flip experiment across three UTF-8 messages."""

import argparse
import csv
import statistics
from pathlib import Path

from channel_lab import SCHEMES, corrupt, decode, differences, encode, to_bits


MESSAGES = ("Привет", "Hello 123", "Цифровой канал связи: проверка 21")
PROBABILITIES = (0.0, 0.05, 0.10, 0.20)
DEFAULT_SEEDS = 1_000
ROOT = Path(__file__).resolve().parent


def summarize(rows):
    """Use pooled bit counts so different message lengths have fair weights."""
    count = len(rows)
    channel_bits = sum(int(row["channel_bits"]) for row in rows)
    source_bits = sum(int(row["source_bits"]) for row in rows)
    channel_errors = sum(int(row["channel_errors"]) for row in rows)
    result_errors = sum(int(row["result_errors"]) for row in rows)
    restored = sum(int(row["fully_restored"]) for row in rows)
    result_ber_values = [float(row["result_ber"]) for row in rows]
    return {
        "runs": count,
        "total_channel_bits": channel_bits,
        "total_channel_errors": channel_errors,
        "channel_ber": f"{channel_errors / channel_bits:.6f}",
        "total_source_bits": source_bits,
        "total_result_errors": result_errors,
        "result_ber": f"{result_errors / source_bits:.6f}",
        "sd_result_ber": f"{statistics.stdev(result_ber_values):.6f}" if count > 1 else "0.000000",
        "fully_restored_count": restored,
        "fully_restored_share": f"{restored / count:.6f}",
        "redundancy_factor": f"{channel_bits / source_bits:.1f}",
        "code_rate": f"{source_bits / channel_bits:.3f}",
    }


def write_csv(path, data):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=data[0].keys())
        writer.writeheader()
        writer.writerows(data)


def run(output_dir, seeds=DEFAULT_SEEDS):
    if seeds < 1:
        raise ValueError("The number of seeds must be positive")
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    per_message = []
    for message in MESSAGES:
        source = to_bits(message)
        for probability in PROBABILITIES:
            for scheme in SCHEMES:
                encoded = encode(source, scheme)
                group = []
                for seed in range(seeds):
                    damaged = corrupt(encoded, "random",
                                      flip_probability=probability, seed=seed)
                    restored = decode(damaged, scheme)
                    channel_errors = differences(encoded, damaged)
                    result_errors = differences(source, restored)
                    row = {
                        "message": message,
                        "scheme": scheme,
                        "flip_probability": probability,
                        "seed": seed,
                        "source_bits": len(source),
                        "channel_bits": len(encoded),
                        "channel_errors": channel_errors,
                        "channel_ber": f"{channel_errors / len(encoded):.6f}",
                        "result_errors": result_errors,
                        "result_ber": f"{result_errors / len(source):.6f}",
                        "fully_restored": int(result_errors == 0),
                        "redundancy_factor": f"{len(encoded) / len(source):.1f}",
                        "code_rate": f"{len(source) / len(encoded):.3f}",
                    }
                    rows.append(row)
                    group.append(row)
                per_message.append({
                    "message": message, "scheme": scheme,
                    "flip_probability": probability, **summarize(group),
                })

    summary = []
    for probability in PROBABILITIES:
        for scheme in SCHEMES:
            group = [row for row in rows if row["scheme"] == scheme and
                     row["flip_probability"] == probability]
            summary.append({
                "scheme": scheme, "flip_probability": probability,
                "message_count": len(MESSAGES), **summarize(group),
            })

    write_csv(output_dir / "random_experiment.csv", rows)
    write_csv(output_dir / "random_summary_by_message.csv", per_message)
    write_csv(output_dir / "random_summary.csv", summary)
    print(f"Wrote {len(rows)} runs, {len(per_message)} message groups "
          f"and {len(summary)} overall groups to {output_dir}")
    return rows, summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=DEFAULT_SEEDS)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    try:
        run(args.output_dir, args.seeds)
    except ValueError as exc:
        parser.exit(1, f"Error: {exc}\n")
