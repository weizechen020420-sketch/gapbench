"""Rolling-origin replay of artificial gaps in a daily CO2 observation series."""
import argparse
import csv
from datetime import date
import json
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
DATA = HERE / "noaa_mlo_daily_2020.csv"
RESULTS = HERE / "results.json"
HORIZONS = (1, 3, 7)
MIN_HISTORY = 60
ONLINE = ("hold", "median", "ridge")
METHODS = ONLINE + ("linear",)
DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def _validate(observations):
    previous = None
    for index, (day, value) in enumerate(observations, start=2):
        if type(day) is not date or (previous is not None and day <= previous):
            raise ValueError(f"Row {index}: dates must be unique and strictly increasing")
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"Row {index}: expected finite positive CO2 in ppm")
        previous = day
    if not observations:
        raise ValueError("No observations")


def read_observations(path=DATA):
    """Read one row per measured day. Missing calendar dates remain absent."""
    observations = []
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows, None) != ["day", "co2_ppm"]:
            raise ValueError("Expected header day,co2_ppm")
        for row in rows:
            if len(row) != 2:
                raise ValueError(f"Line {rows.line_num}: expected two fields")
            day, value = row
            try:
                parsed = date.fromisoformat(day)
            except ValueError as exc:
                raise ValueError(f"Line {rows.line_num}: invalid date") from exc
            if parsed.isoformat() != day:
                raise ValueError(f"Line {rows.line_num}: use YYYY-MM-DD")
            if not DECIMAL.fullmatch(value):
                raise ValueError(f"Line {rows.line_num}: invalid CO2 number")
            observations.append((parsed, float(value)))
    _validate(observations)
    return observations


def _rounded(x):
    if not math.isfinite(x):
        raise ValueError("Non-finite result")
    return round(x, 6) or 0.0


def summarize(rows):
    summary = {}
    for horizon in HORIZONS:
        subset = [r for r in rows if r["days"] == horizon]
        n = len(subset)
        stats = {"n": n}
        for method in METHODS:
            errors = [r[method] - r["actual"] for r in subset]
            stats[method] = {
                "mae": _rounded(math.fsum(map(abs, errors)) / n) if n else None,
                "rmse": _rounded(math.sqrt(math.fsum(e*e for e in errors) / n)) if n else None,
                "bias": _rounded(math.fsum(errors) / n) if n else None,
            }
        summary[str(horizon)] = stats
    return summary


def evaluate(observations, forecast=None):
    """Use only each origin's observed prefix. Score the last masked day."""
    if forecast is None:
        from models import forecast
    observations = list(observations)
    _validate(observations)
    rows = []
    for i in range(MIN_HISTORY, len(observations)):
        before, left = observations[i-1]
        start = observations[i][0]
        for days in HORIZONS:
            if i + days >= len(observations):
                break
            recovery, right = observations[i+days]
            # With sorted unique dates, equality guarantees every intervening
            # calendar day, including the first masked day, has a measurement.
            if (recovery - before).days != days + 1:
                continue
            estimates = forecast(observations[:i], days)
            target, actual = observations[i+days-1]
            row = dict(start=start.isoformat(), target=target.isoformat(),
                       days=days, actual=actual)
            for method in ONLINE:
                value = estimates.get(method)
                if type(value) not in (int, float) or not math.isfinite(value):
                    raise ValueError(f"Invalid prediction for {method} at {start}")
                row[method] = _rounded(value)
            # Retrospective only. The recovery value never enters forecast().
            row["linear"] = _rounded(left + (right-left) * (days / (days+1)))
            rows.append(row)
    return {"rows": rows, "summary": summarize(rows)}


def build():
    return evaluate(read_observations())


def encode(results):
    return (json.dumps(results, indent=2, allow_nan=False) + "\n").encode("utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="compare regenerated JSON with results.json without writing")
    args = parser.parse_args(argv)
    try:
        result = build()
        raw = encode(result)
        if args.check:
            if RESULTS.read_bytes() != raw:
                print("results.json differs from the replay", file=sys.stderr)
                return 1
            print(f"PASS | {len(result['rows'])} windows | results.json reproduced")
        else:
            sys.stdout.buffer.write(raw)
    except (OSError, ValueError, csv.Error, ArithmeticError) as exc:
        print(f"gapbench: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
