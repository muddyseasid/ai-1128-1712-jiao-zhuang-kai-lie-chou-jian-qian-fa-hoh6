from dataclasses import replace
from math import isfinite

from ..settings import SIGNALS, TARGET_MAX


def signed_perturbations(binding_card, binding_card_reference, fractions):
    for fraction in fractions:
        if not isfinite(fraction) or not 0 < fraction <= .5:
            raise ValueError('invalid_perturbation_fraction')
    for position, (signal, label, low, high) in enumerate(SIGNALS):
        raw = binding_card.values[position]
        if raw is None:
            yield label, None, (), ()
            continue
        scale = binding_card_reference.binding_card_scales[position]
        probes = []
        values = []
        for fraction in fractions:
            for direction in (-1, 1):
                moved = max(low, min(high, raw + direction * fraction * scale.span))
                binding_card_observed = list(binding_card.values)
                binding_card_observed[position] = moved
                probes.append(replace(binding_card, values=tuple(binding_card_observed)))
                values.append(moved)
        yield label, raw, tuple(values), tuple(probes)


def summarize_perturbation(base, estimates, support, fractions, start):
    if not estimates:
        return {'observed': None, 'samples': [], 'swing': None, 'at_trained_support': False}
    entries = []
    for index, estimate_binding_card in enumerate(estimates):
        result = estimate_binding_card.value
        if not isfinite(result) or not 0 <= result <= TARGET_MAX:
            raise ValueError('bad_sensitivity_prediction')
        entries.append({'value': round(support[index], 5), 'forecast': round(result, 5),
                        'shift': round(result - base, 5), 'fraction': fractions[index // 2],
                        'direction': 'lower' if index % 2 == 0 else 'upper'})
    binding_card_observed = min(estimates, key=lambda item: item.value), max(estimates, key=lambda item: item.value)
    return {'observed': start, 'samples': entries,
            'swing': round(binding_card_observed[1].value - binding_card_observed[0].value, 5),
            'at_trained_support': all(not estimate.feature_evidence.crack_probability_out_of_reference for estimate in estimates)}
