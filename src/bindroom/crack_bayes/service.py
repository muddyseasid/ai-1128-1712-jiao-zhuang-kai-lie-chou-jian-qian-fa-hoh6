from collections import defaultdict
from math import isfinite
from statistics import fmean, median

import numpy as np

from ..spine_features.service import encode_binding_card, fit_binding_card_reference
from ..settings import CLASSIFIER, SIGNALS, TARGET_MAX
from .contracts import CrackProbabilityFit, CrackProbability
from .estimator import fit_crack_probability_estimator


def historical_reference(pulltest_slip_outcomes):
    return (sum(pulltest_slip_outcomes) + .5) / (len(pulltest_slip_outcomes) + 1)


def fit(binding_card_history):
    pairs = tuple(binding_card_history)
    if len(pairs) < 24:
        raise ValueError('insufficient_fit_history')
    binding_card_reference = fit_binding_card_reference(pair.binding_card for pair in pairs)
    pulltest_slip_outcomes = [pair.target for pair in pairs]
    if CLASSIFIER and len(set(pulltest_slip_outcomes)) < 2:
        raise ValueError('single_class_history')
    if not all(isfinite(value) and 0 <= value <= TARGET_MAX for value in pulltest_slip_outcomes):
        raise ValueError('outcome_outside_target')
    pooled = historical_reference(pulltest_slip_outcomes)
    grouped = defaultdict(list)
    for pair in pairs:
        grouped[pair.binding_card.binding_class].append(pair.target)
    baselines = {group: (historical_reference(values) * len(values) + 6 * pooled) / (len(values) + 6)
                 for group, values in grouped.items()}
    matrix = np.asarray([encode_binding_card(binding_card_reference, pair.binding_card).vector for pair in pairs], dtype=float)
    crack_probability_model = fit_crack_probability_estimator(matrix, np.asarray(pulltest_slip_outcomes))
    return CrackProbabilityFit(crack_probability_model, binding_card_reference, pooled, baselines, len(pairs))


def bulk(crack_probability_fit, entries):
    array = np.asarray(entries, dtype=float)
    crack_probability = crack_probability_fit.crack_probability_estimator.predict_proba(array)[:, 1] if CLASSIFIER else crack_probability_fit.crack_probability_estimator.predict(array)
    return np.clip(crack_probability, 0, TARGET_MAX).tolist()


def estimate_binding_card(crack_probability_fit, binding_card, attribution=False):
    actual = encode_binding_card(crack_probability_fit.binding_card_reference, binding_card)
    variants = [actual.vector]
    if attribution:
        for index, scale in enumerate(crack_probability_fit.binding_card_reference.binding_card_scales):
            variants.append(encode_binding_card(crack_probability_fit.binding_card_reference, binding_card, (index, scale.center)).vector)
    predicted, *counterfactual = bulk(crack_probability_fit, variants)
    if not isfinite(predicted):
        raise ValueError('nonfinite_prediction')
    differences = [(signal[1], predicted - result) for signal, result in zip(SIGNALS, counterfactual)]
    ordered = tuple(sorted(differences, key=lambda item: (-abs(item[1]), item[0])))
    return CrackProbability(binding_card.key, predicted, crack_probability_fit.baseline_for(binding_card.binding_class), actual, ordered)


def estimate_binding_card_batch(crack_probability_fit, binding_cards):
    rows = tuple(binding_cards)
    if not rows:
        return ()
    encodings = [encode_binding_card(crack_probability_fit.binding_card_reference, binding_card) for binding_card in rows]
    values = bulk(crack_probability_fit, [item.vector for item in encodings])
    return tuple(CrackProbability(row.key, value, crack_probability_fit.baseline_for(row.binding_class), binding_card_vector, ())
                 for row, value, binding_card_vector in zip(rows, values, encodings, strict=True))


def crack_probability_sensitivity(crack_probability_fit, binding_card, fractions=(.1, .25)):
    from .sensitivity import signed_perturbations, summarize_perturbation
    base = estimate_binding_card(crack_probability_fit, binding_card).value
    result = []
    for field, binding_card_observed, raw_probes, probes in signed_perturbations(binding_card, crack_probability_fit.binding_card_reference, fractions):
        variations = estimate_binding_card_batch(crack_probability_fit, probes)
        result.append({'signal': field, **summarize_perturbation(base, variations, raw_probes, fractions, binding_card_observed)})
    return {'key': binding_card.key, 'base': base, 'signals': result}


def spot_effect(crack_probability_fit, binding_cards, chosen):
    from .spotcheck import group_effect
    return group_effect(crack_probability_fit, binding_cards, chosen)


def worst_cases(crack_probability_fit, binding_inspection_holdout, limit=6):
    if not 1 <= limit <= 20:
        raise ValueError('invalid_failure_limit')
    rows = []
    for pair in binding_inspection_holdout:
        result = estimate_binding_card(crack_probability_fit, pair.binding_card)
        error = abs(result.value - pair.target)
        crack_probability_baseline = abs(result.crack_probability_baseline - pair.target)
        if error > crack_probability_baseline:
            rows.append({'key': pair.binding_card.key, 'cohort': pair.binding_card.binding_class,
                         'estimate': round(result.value, 3), 'baseline': round(result.crack_probability_baseline, 3),
                         'residual': round(result.value - pair.target, 3), 'miss': round(error, 3)})
    return sorted(rows, key=lambda row: (-row['miss'], row['key']))[:limit]
