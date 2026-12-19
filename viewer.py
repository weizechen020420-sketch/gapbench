"""Build GapBench's self-contained HTML from the local observations and scores."""
import argparse
import csv
from datetime import date
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "noaa_mlo_daily_2020.csv"
RESULTS = ROOT / "results.json"
TEMPLATE = ROOT / "viewer.tmpl"
OUTPUT = ROOT / "index.html"
METHODS = ("hold", "median", "ridge", "linear")
DAYS = (1, 3, 7)
YEAR_START = date(2020, 1, 1)
MARK = "__GAPBENCH_DATA__"


def day_index(value):
    """Use integer calendar days, including leap day and absent observations."""
    day = date.fromisoformat(value)
    if day.year != 2020 or day.isoformat() != value:
        raise ValueError(f"expected YYYY-MM-DD in 2020, got {value!r}")
    return (day - YEAR_START).days


def observations(path=DATA):
    values = [None] * (date(2021, 1, 1) - YEAR_START).days
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, []) != ["day", "co2_ppm"]:
            raise ValueError("expected day,co2_ppm")
        for day, ppm in reader:
            i, value = day_index(day), float(ppm)
            if values[i] is not None or not math.isfinite(value) or value <= 0:
                raise ValueError(f"duplicate date or invalid reading on {day}")
            values[i] = value
    return values


def numeric(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("expected finite number")
    return value


def prepare(values, results):
    """Cross-check the joined dates, observations and scores before embedding."""
    groups = {n: [] for n in DAYS}
    seen = set()
    for row in results["rows"]:
        n, start, target = row["days"], day_index(row["start"]), day_index(row["target"])
        if type(n) is not int or n not in groups or (n, start) in seen:
            raise ValueError(f"invalid or repeated case {n}/{start}")
        if (start < 1 or target + 1 >= len(values) or target != start + n - 1
                or None in values[start-1:target+2]):
            raise ValueError(f"invalid gap or missing reference near {row['start']}")
        seen.add((n, start))
        case = {m: numeric(row[m]) for m in (*METHODS, "actual")}
        # Evaluate at the last hidden day, one day before recovery.
        expected = (values[start-1] + n * values[target+1]) / (n + 1)
        if (case["actual"] != values[target] or case["hold"] != values[start-1]
                or abs(case["linear"] - expected) > 1e-6):
            raise ValueError(f"observation mismatch at {row['target']}")
        groups[n].append(dict(case, start=start, target=target))

    summary = {}
    for n, rows in groups.items():
        rows.sort(key=lambda row: row["start"])
        stats = results["summary"][str(n)]
        if not rows or stats["n"] != len(rows):
            raise ValueError(f"{n}-day case count mismatch")
        summary[n] = {}
        for method in METHODS:
            errors = [row[method] - row["actual"] for row in rows]
            scores = dict(mae=sum(map(abs, errors))/len(rows),
                          rmse=math.sqrt(sum(e*e for e in errors)/len(rows)),
                          bias=sum(errors)/len(rows))
            for name, expected in scores.items():
                # Input predictions and scores are independently rounded to six decimals.
                if abs(numeric(stats[method][name]) - expected) > 1.1e-6:
                    raise ValueError(f"{n}-day {method} {name} mismatch")
            summary[n][method] = {k: stats[method][k] for k in scores}
    return dict(values=values, groups=groups, summary=summary)


def build():
    payload = prepare(observations(), json.loads(RESULTS.read_text(encoding="utf-8")))
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(MARK) != 1:
        raise ValueError("expected a single data placeholder in viewer.tmpl")
    # Only numbers, nulls, and fixed field names reach the script element.
    data = json.dumps(payload, separators=(",", ":"), allow_nan=False)
    return template.replace(MARK, data).encode("utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUTPUT, help="HTML output or check target")
    parser.add_argument("--check", action="store_true", help="compare bytes without writing")
    args = parser.parse_args(argv)
    try:
        html = build()
        if args.check:
            if not args.out.is_file() or args.out.read_bytes() != html:
                print(f"viewer mismatch: {args.out}", file=sys.stderr)
                return 1
            print(f"viewer OK ({len(html)} bytes)")
        else:
            if args.out.resolve() in (DATA, TEMPLATE, RESULTS, Path(__file__).resolve()):
                raise ValueError("refusing to overwrite a source file")
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_bytes(html)
            print(f"wrote {args.out} ({len(html)} bytes)")
    except (OSError, KeyError, TypeError, ValueError, OverflowError, csv.Error) as exc:
        print(f"viewer: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
