"""Reproducible deterministic comparison for the course report."""

import csv
from pathlib import Path

from channel_lab import SCHEMES, to_bits, encode, decode, corrupt, differences


def run(output):
    source = to_bits('Привет')
    rows = []
    for length in (1, 2, 3, 4, 6, 8, 9):
        for start in range(1, 13):
            for scheme in SCHEMES:
                encoded = encode(source, scheme)
                damaged = corrupt(encoded, 'burst', start, length)
                restored = decode(damaged, scheme)
                rows.append({
                    'message': 'Привет',
                    'source_bits': len(source),
                    'scheme': scheme,
                    'noise': 'burst',
                    'burst_start': start,
                    'burst_length': length,
                    'channel_bits': len(encoded),
                    'channel_errors': differences(encoded, damaged),
                    'result_errors': differences(source, restored),
                    'code_rate': f'{len(source) / len(encoded):.3f}',
                })
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f'Wrote {len(rows)} runs to {output}')


if __name__ == '__main__':
    run(Path(__file__).resolve().parent / 'results' / 'burst_experiment.csv')
