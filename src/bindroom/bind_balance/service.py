from collections import defaultdict
from datetime import timedelta

from ..bind_probe.contracts import SamplingSheetCapacity
from ..bind_probe.service import prepare_sampling_sheet, propose_sampling_sheet_line
from ..pulltest_replay.service import review_crack_probability as make_decision
from ..crack_bayes.service import estimate_binding_card_batch
from .accounting import crack_probability_observed_risk, balance_sampling_sheet, settle_sampling_sheet
from .contracts import Comparison, Readout


def sampling_sheet_replay_shift(binding_card_observed):
    """胶装日和同工艺批。"""
    proof_correction_stamp = binding_card_observed.logged_at
    return (proof_correction_stamp.date(), binding_card_observed.binding_class)


def sampling_sheet_replay_batches(crack_probability_fit, binding_inspection_report, binding_card_history, sampling_sheet_capacity):
    sampling_sheet_by_shift = defaultdict(list)
    estimates = estimate_binding_card_batch(crack_probability_fit, (row.binding_card for row in binding_card_history))
    for pair, estimate in zip(binding_card_history, estimates, strict=True):
        sampling_sheet_by_shift[sampling_sheet_replay_shift(pair.binding_card)].append((pair, estimate))
    for _, pairs in sorted(sampling_sheet_by_shift.items()):
        cutoff = max(pair.binding_card.proof_received for pair, _ in pairs) + timedelta(minutes=1)
        forecasts, crack_probability_baseline, truth = [], [], {}
        for pair, estimate_binding_card in pairs:
            check = make_decision(pair.binding_card, estimate_binding_card, binding_inspection_report)
            forecasts.append(propose_sampling_sheet_line(pair.binding_card, check, cutoff))
            crack_probability_baseline.append(propose_sampling_sheet_line(pair.binding_card, check, cutoff, crack_probability_observed_risk(estimate_binding_card.crack_probability_baseline)))
            truth[pair.binding_card.key] = pair.target
        proposed = prepare_sampling_sheet(forecasts, sampling_sheet_capacity)
        prior = prepare_sampling_sheet(crack_probability_baseline, sampling_sheet_capacity)
        balance_sampling_sheet(proposed, sampling_sheet_capacity)
        balance_sampling_sheet(prior, sampling_sheet_capacity)
        yield proposed, prior, truth


def _aggregate(readouts):
    binding_card_population = defaultdict(lambda: defaultdict(int))
    for sheet in readouts:
        for group, counters in sheet.per_group.items():
            for name, delta in counters.items():
                binding_card_population[group][name] += delta
    return Readout(sum(sheet.sampling_sheet_selected for sheet in readouts), sum(sheet.exposed for sheet in readouts),
                   sum(sheet.missed for sheet in readouts), sum(sheet.held_exposure for sheet in readouts),
                   round(sum(sheet.value for sheet in readouts), 4), {key: dict(value) for key, value in binding_card_population.items()})


def compare(crack_probability_fit, binding_inspection_report, binding_card_history, sampling_sheet_capacity):
    crack_probability_model, crack_probability_baseline, gained, lost = [], [], set(), set()
    for crack_probability, prior, outcome in sampling_sheet_replay_batches(crack_probability_fit, binding_inspection_report, binding_card_history, sampling_sheet_capacity):
        crack_probability_model.append(settle_sampling_sheet(crack_probability, outcome))
        crack_probability_baseline.append(settle_sampling_sheet(prior, outcome))
        a = {row.propose_sampling_sheet_line.key for row in crack_probability.sampling_sheet_selected()}
        b = {row.propose_sampling_sheet_line.key for row in prior.sampling_sheet_selected()}
        gained.update(a - b)
        lost.update(b - a)
    return Comparison(_aggregate(crack_probability_model), _aggregate(crack_probability_baseline), tuple(sorted(lost)), tuple(sorted(gained)))


def districts(sampling_sheet):
    from .accounting import sampling_sheet_totals
    return sampling_sheet_totals(sampling_sheet)


def sampling_sheet_budget_curve(crack_probability_fit, binding_inspection_report, binding_card_history, maximum=30, step=5):
    if not 0 < maximum <= 150 or step < 1:
        raise ValueError('invalid_curve_range')
    curve = []
    for amount in range(0, maximum + 1, step):
        result = compare(crack_probability_fit, binding_inspection_report, binding_card_history, SamplingSheetCapacity(amount, tuple([amount * 3] * 3), 6)).json()
        curve.append({'budget': amount, 'selected': result['model']['selected'], 'exposed': result['model']['exposed'],
                      'missed': result['model']['missed'], 'value': result['model']['value'],
                      'delta': result['delta']})
    return curve


def operations_readout(sampling_sheet, pulltest_slip_outcomes):
    from .audit import sampling_sheet_channel_summary, crack_probability_exposure_by_group, order_key
    accepted = sampling_sheet.sampling_sheet_selected()
    ordered = sorted(
        (order_key(row.propose_sampling_sheet_line.sampling_sheet_priority, row.propose_sampling_sheet_line.sampling_sheet_hours_left, row.propose_sampling_sheet_line.key) for row in accepted)
    )
    return {'channels': sampling_sheet_channel_summary(sampling_sheet), 'groups': crack_probability_exposure_by_group(sampling_sheet.rows, pulltest_slip_outcomes),
            'first_scheduled': ordered[0][2] if ordered else None,
            'last_scheduled': ordered[-1][2] if ordered else None}


def sampling_sheet_physical_readout(binding_card, estimate, assignment, binding_card_reference):
    from .physical_cost import sampling_sheet_dispatch_evidence
    centers = tuple(scale.center for scale in binding_card_reference.binding_card_scales)
    return sampling_sheet_dispatch_evidence(binding_card, estimate, assignment.propose_sampling_sheet_line.sampling_sheet_resource_units, centers, assignment.status != 'held')
