"""Verify the frozen daily CSV or compare it with a local copy of NOAA's trend file."""
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import argparse
import csv
import io
from pathlib import Path

FROZEN = Path(__file__).with_name('noaa_mlo_daily_2020.csv')
DIGEST = 'f458960e2621dd47547442cfbfd72a1d2532581c34726365d7292a555ac2eb2b'


def extract(lines):
    """Return a canonical two-column extract, omitting absent calendar days."""
    pairs = {}
    for i, raw in enumerate(lines, 1):
        cells = raw.split()
        if not cells or cells[0] != '2020':
            continue
        if len(cells) != 5:
            raise ValueError(f'Unexpected row format at line {i}')
        day = date(2020, int(cells[1]), int(cells[2]))
        value = Decimal(cells[4])
        if day in pairs or not value.is_finite() or value <= 0:
            raise ValueError(f'Duplicate or invalid record on {day}')
        pairs[day] = value
    if not pairs:
        raise ValueError('No 2020 daily records')
    return ('day,co2_ppm\n' + ''.join(f'{d},{pairs[d]}\n' for d in sorted(pairs))).encode()


def check(sample, source=None):
    if sha256(sample).hexdigest() != DIGEST:
        raise ValueError('Unexpected CSV bytes. Check the snapshot and line endings.')
    if source is not None and extract(source) != sample:
        raise ValueError('The supplied source differs from the frozen extract')
    rows = list(csv.DictReader(io.StringIO(sample.decode())))
    dates = {date.fromisoformat(r['day']) for r in rows}
    if len(dates) != len(rows) or any(d.year != 2020 for d in dates):
        raise ValueError('Unexpected or repeated date')
    calendar = {date(2020, 1, 1) + timedelta(days=i) for i in range(366)}
    return sorted(calendar - dates)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, help='NOAA co2_daily_mlo.txt, already downloaded')
    args = p.parse_args()
    try:
        data = args.source.read_text(encoding='utf-8').splitlines() if args.source else None
        gaps = check(FROZEN.read_bytes(), data)
        print(f'OK · {366-len(gaps)} published values · {len(gaps)} dates absent')
        print(' '.join(d.isoformat() for d in gaps))
    except (ValueError, InvalidOperation, OSError) as error:
        p.error(str(error))
