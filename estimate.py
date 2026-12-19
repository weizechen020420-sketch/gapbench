"""Produce a dated, history-only forecast. Never edit a recorder's source file."""
import argparse
import csv
from datetime import date, timedelta
import json
from pathlib import Path

from gapbench import DATA, HORIZONS, MIN_HISTORY, read_observations
from models import forecast


def as_of(observations, cutoff):
    past = [(d, v) for d, v in observations if d <= cutoff]
    if len(past) < MIN_HISTORY:
        raise ValueError(f'At least {MIN_HISTORY} measurements through the requested day are required')
    if past[-1][0] != cutoff:
        raise ValueError('No measurement on the requested origin. Choose a measured day.')
    return {
        'kind': 'estimate', 'unit': 'ppm', 'origin': cutoff.isoformat(),
        'history_n': len(past), 'last_observed': past[-1][1],
        'forecasts': [
            {'days': h, 'target': (cutoff + timedelta(days=h)).isoformat(),
             **{k: round(v, 6) for k, v in forecast(past, h).items()}}
            for h in HORIZONS
        ]
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=DATA)
    parser.add_argument('--as-of', type=date.fromisoformat,
                        help='Origin date YYYY-MM-DD, default last observed date')
    args = parser.parse_args()
    try:
        series = read_observations(args.input)
        result = as_of(series, args.as_of or series[-1][0])
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, ArithmeticError, csv.Error) as exc:
        parser.error(str(exc))
