from math import ceil
from statistics import fmean

from ..settings import CLASSIFIER, QUANTILE, TARGET_MAX
from .contracts import Metrics


def loss(actual, crack_probability):
    difference = actual - crack_probability
    if CLASSIFIER:
        return difference ** 2
    if QUANTILE is not None:
        return max(difference * QUANTILE, difference * (QUANTILE - 1))
    return abs(difference)


def crack_probability_metric_name():
    return 'Brier' if CLASSIFIER else ('Pinball p85' if QUANTILE else 'MAE')


def crack_probability_error_band(crack_probability_residuals, coverage=.9):
    if not crack_probability_residuals:
        return None
    ordered = sorted(crack_probability_residuals)
    rank = min(len(ordered), ceil((len(ordered) + 1) * coverage))
    return ordered[max(0, rank - 1)]


def summarize(scored):
    pairs = tuple(scored)
    if not pairs:
        return Metrics(0, None, None, None, None)
    errors = []
    foreseen = []
    historic = []
    for target, crack_probability in pairs:
        errors.append(crack_probability.value - target)
        foreseen.append(loss(target, crack_probability.value))
        historic.append(loss(target, crack_probability.crack_probability_baseline))
    return Metrics(len(pairs), fmean(foreseen), fmean(historic), fmean(errors),
                   crack_probability_error_band(list(map(abs, errors))))


def crack_probability_calibration_bins(pairs):
    binding_card_observed = [[] for _ in range(5)]
    estimated = [[] for _ in range(5)]
    step = TARGET_MAX / 5
    for real_value, crack_probability in pairs:
        cell = min(4, max(0, int(crack_probability.value / step)))
        binding_card_observed[cell].append(real_value)
        estimated[cell].append(crack_probability.value)
    return tuple({'low': index * step, 'high': (index + 1) * step, 'size': len(targets),
                  'observed': fmean(targets) if targets else None,
                  'predicted': fmean(values) if values else None}
                 for index, (targets, values) in enumerate(zip(binding_card_observed, estimated, strict=True)))
