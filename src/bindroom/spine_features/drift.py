from bisect import bisect_right
from math import log

from .scaling import binding_card_percentile
from ..settings import SIGNALS


def binding_card_cutpoints(values):
    valid = [item for item in values if item is not None]
    if not valid:
        return ()
    return tuple(sorted({binding_card_percentile(valid, mark) for mark in (.1, .25, .5, .75, .9)}))


def binding_card_histogram(points, data):
    cells = [0] * (2 + len(points))
    for value in data:
        index = len(cells) - 1 if value is None else bisect_right(points, value)
        cells[index] += 1
    return cells


def binding_card_population_distance(binding_card_reference, active_binding_cards):
    if len(binding_card_reference) != len(active_binding_cards) or not binding_card_reference:
        raise ValueError('incompatible_distribution_buckets')
    if min(binding_card_reference) < 0 or min(active_binding_cards) < 0:
        raise ValueError('negative_bucket_count')
    if not sum(active_binding_cards) or not sum(binding_card_reference):
        return None
    before = sum(binding_card_reference) + .5 * len(binding_card_reference)
    after = sum(active_binding_cards) + .5 * len(active_binding_cards)
    total = 0.0
    for expected, result in zip(binding_card_reference, active_binding_cards, strict=True):
        old_share, new_share = (expected + .5) / before, (result + .5) / after
        total += (new_share - old_share) * log(new_share / old_share)
    return total


def population(crack_probability_training, active_binding_cards):
    earlier, now = tuple(crack_probability_training), tuple(active_binding_cards)
    result = []
    for column, descriptor in enumerate(SIGNALS):
        before = [item.values[column] for item in earlier]
        after = [item.values[column] for item in now]
        points = binding_card_cutpoints(before)
        expected = binding_card_histogram(points, before)
        binding_card_observed = binding_card_histogram(points, after)
        psi = binding_card_population_distance(expected, binding_card_observed)
        stable = len(earlier) >= 24 and len(now) >= 12
        result.append({'signal': descriptor[0], 'label': descriptor[1], 'breakpoints': points,
                       'reference': expected, 'current': binding_card_observed, 'psi': round(psi, 5) if psi is not None else None,
                       'state': 'low_support' if not stable else ('review' if psi is not None and psi >= .25 else 'ok'),
                       'missing_then': expected[-1], 'missing_now': binding_card_observed[-1]})
    return result
