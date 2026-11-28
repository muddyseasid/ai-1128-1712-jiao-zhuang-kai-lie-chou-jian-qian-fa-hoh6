from math import sqrt
from collections import defaultdict

from ..crack_bayes.service import estimate_binding_card_batch
from ..settings import COHORTS, TARGET_MAX, MIN_GROUP, CLASSIFIER
from .contracts import BindingInspectionReport, BindingInspection
from .validation import crack_probability_calibration_bins, crack_probability_metric_name, summarize


def replay_sampling_sheet(crack_probability_fit, binding_inspection_holdout):
    estimates = estimate_binding_card_batch(crack_probability_fit, (example.binding_card for example in binding_inspection_holdout))
    all_pairs = []
    groups = defaultdict(list)
    for example, crack_probability in zip(binding_inspection_holdout, estimates, strict=True):
        actual_estimate = (example.target, crack_probability)
        all_pairs.append(actual_estimate)
        groups[example.binding_card.binding_class].append(actual_estimate)
    combined = summarize(all_pairs)
    acceptable = combined.count >= 16 and combined.crack_probability_error <= combined.crack_probability_baseline_error * 1.05
    reason = ('backcheck_ok' if acceptable else 'holdout_too_small' if combined.count < 16
              else 'baseline_better')
    if acceptable and CLASSIFIER and len({actual for actual, _ in all_pairs}) < 2:
        acceptable, reason = False, 'holdout_single_class'
    return BindingInspectionReport(combined, {group: summarize(groups[group]) for group in COHORTS},
                     crack_probability_calibration_bins(all_pairs), acceptable, reason, crack_probability_metric_name())


def review_crack_probability(binding_card, crack_probability, binding_inspection_report):
    evidence = crack_probability.feature_evidence
    group = binding_inspection_report.groups.get(binding_card.binding_class)
    reason = None
    requires_review = False
    if not evidence.crack_probability_known_group or evidence.crack_probability_group_support < MIN_GROUP:
        reason, requires_review = 'unknown_or_sparse_cohort', True
    elif len(evidence.missing) >= 2:
        reason, requires_review = 'insufficient_readings', True
    elif len(evidence.crack_probability_out_of_reference) >= 2:
        reason, requires_review = 'outlying_signals', True
    elif not binding_inspection_report.usable:
        reason = binding_inspection_report.reason
    elif group.count >= MIN_GROUP and group.crack_probability_error > group.crack_probability_baseline_error * 1.25:
        reason = 'local_baseline_better'
    chosen = crack_probability.crack_probability_baseline if reason else crack_probability.value
    band = group.crack_probability_error_width if group and group.count >= MIN_GROUP else binding_inspection_report.overall.crack_probability_error_width
    width = band if band is not None else TARGET_MAX
    lower, upper = max(0.0, chosen - width), min(TARGET_MAX, chosen + width)
    # Local reliability from the frozen holdout. Shrink small cells towards
    # the probability prediction before using the upper Wilson endpoint.
    cell = next((bucket for bucket in binding_inspection_report.reliability if bucket['low'] <= chosen < bucket['high']), binding_inspection_report.reliability[-1])
    support = cell['size']
    if support and binding_inspection_report.usable and reason is None:
        rate = (support * cell['observed'] + 7 * chosen) / (support + 7)
        n = support + 7
        factor = 1.96 ** 2
        center = (rate + factor / (2 * n)) / (1 + factor / n)
        span = 1.96 * sqrt(rate * (1 - rate) / n + factor / (4 * n ** 2)) / (1 + factor / n)
        lower = max(0, min(chosen, center - span))
        upper = min(1, max(chosen, center + span))
    crack_probability_exposure = upper
    return BindingInspection(chosen, lower, upper, reason, requires_review, crack_probability_exposure)


def binding_inspection_register(binding_cards, crack_probabilitys, binding_inspection_report):
    result = defaultdict(lambda: {'tickets': 0, 'manual': 0, 'fallback': 0, 'flags': {}})
    for row in binding_cards:
        decision = review_crack_probability(row, crack_probabilitys[row.key], binding_inspection_report)
        group = result[row.binding_class]
        group['tickets'] += 1
        if decision.requires_review:
            group['manual'] += 1
        if decision.fallback is not None:
            group['fallback'] += 1
            group['flags'][decision.fallback] = group['flags'].get(decision.fallback, 0) + 1
    return dict(result)


def imprint_book_eligibility(binding_inspection_report):
    reasons = []
    if not binding_inspection_report.usable:
        reasons.append(binding_inspection_report.reason)
    if binding_inspection_report.overall.count < 16:
        reasons.append('holdout_under_sixteen')
    if binding_inspection_report.overall.crack_probability_error > binding_inspection_report.overall.crack_probability_baseline_error:
        reasons.append('model_worse_than_historical_baseline')
    if any(group.count < MIN_GROUP for group in binding_inspection_report.groups.values()):
        reasons.append('cohort_support_incomplete')
    return {'blocked': bool(reasons), 'reasons': reasons, 'metric': binding_inspection_report.metric,
            'count': binding_inspection_report.overall.count, 'model_loss': binding_inspection_report.overall.crack_probability_error,
            'baseline_loss': binding_inspection_report.overall.crack_probability_baseline_error}
