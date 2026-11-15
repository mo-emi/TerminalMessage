"""Repeatable Bernoulli bit-flip experiment with fixed seeds."""

import csv
import statistics
from pathlib import Path

from channel_lab import SCHEMES, to_bits, encode, decode, corrupt, differences


def main():
    source = to_bits('Привет')
    rows = []
    summary = []
    for probability in (0.0, 0.05, 0.10, 0.20):
        for scheme in SCHEMES:
            errors = []
            for seed in range(100):
                encoded = encode(source, scheme)
                damaged = corrupt(encoded, 'random', flip_probability=probability,
                                  seed=seed)
                restored = decode(damaged, scheme)
                result_errors = differences(source, restored)
                errors.append(result_errors)
                rows.append({
                    'message': 'Привет',
                    'scheme': scheme,
                    'flip_probability': probability,
                    'seed': seed,
                    'source_bits': len(source),
                    'channel_bits': len(encoded),
                    'channel_errors': differences(encoded, damaged),
                    'result_errors': result_errors,
                    'result_ber': f'{result_errors / len(source):.6f}',
                    'code_rate': f'{len(source) / len(encoded):.3f}',
                })
            summary.append({
                'scheme': scheme,
                'flip_probability': probability,
                'runs': len(errors),
                'mean_result_errors': f'{statistics.mean(errors):.3f}',
                'sd_result_errors': f'{statistics.stdev(errors):.3f}',
                'mean_result_ber': f'{statistics.mean(errors) / len(source):.6f}',
                'error_free_runs': sum(error == 0 for error in errors),
            })
    output = Path(__file__).resolve().parent / 'results'
    output.mkdir(exist_ok=True)
    for name, data in [('random_experiment.csv', rows),
                       ('random_summary.csv', summary)]:
        with (output / name).open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=data[0].keys())
            writer.writeheader()
            writer.writerows(data)
    print(f'Wrote {len(rows)} runs and {len(summary)} summary rows to {output}')


if __name__ == '__main__':
    main()
