"""Compare review effort and released forecast errors on exactly the same windows."""
import argparse
import json
from pathlib import Path

from field_policy import automatic_baselines, evaluate


def compare(rows, penalty=5):
    if type(penalty) is not int or penalty < 0:
        raise ValueError('Use a nonnegative integer penalty')
    decisions = evaluate(rows, 1.0)
    if any(r['actual'] is None for r in decisions):
        raise ValueError('This comparison requires a known target for every row')
    def score(reviews, errors):
        return dict(reviews=reviews, misses=errors, cost=reviews + errors * penalty)

    strategies = {'review_all': score(len(rows), 0)}
    for method, result in automatic_baselines(rows, 1.0).items():
        strategies[method] = score(0, result['misses'])
    reviews = sum(r['decision'] == 'review' for r in decisions)
    misses = sum(r['decision'] == 'auto' and r['over_budget'] for r in decisions)
    strategies['selective'] = score(reviews, misses)
    return strategies


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--penalty', type=int, default=5, help='cost per error above 1 ppm')
    args = p.parse_args()
    items = json.loads(Path(__file__).with_name('results.json').read_bytes())['rows']
    try:
        print(json.dumps(compare(items, args.penalty), indent=2))
    except ValueError as error:
        p.error(str(error))
