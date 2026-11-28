from collections import defaultdict
from math import fsum

from .service import estimate_binding_card_batch


def group_effect(crack_probability_fit, binding_cards, chosen):
    rows = tuple(binding_cards)
    if len(rows) < 4:
        raise ValueError('too_few_spot_rows')
    estimates = estimate_binding_card_batch(crack_probability_fit, (row for row in rows))
    buckets = defaultdict(list)
    for row, estimate in zip(rows, estimates, strict=True):
        buckets[row.binding_class].append(estimate.value - estimate.crack_probability_baseline)
    result = []
    for binding_class in sorted(buckets):
        values = buckets[binding_class]
        result.append({'cohort': binding_class, 'rows': len(values), 'mean_shift': round(fsum(values) / len(values), 5)})
    ordered = {entry['cohort']: entry for entry in result}
    if chosen not in ordered:
        raise ValueError('unknown_spot_group')
    return {'chosen': chosen, 'groups': result, 'completed': ordered[chosen]['rows'] >= 2}
