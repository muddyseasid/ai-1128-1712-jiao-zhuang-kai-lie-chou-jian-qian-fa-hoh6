from collections import Counter
from dataclasses import replace

import pytest

from bindroom.bind_probe.service import prepare_sampling_sheet, propose_sampling_sheet_line
from bindroom.bind_balance.accounting import crack_probability_observed_risk, balance_sampling_sheet, settle_sampling_sheet
from bindroom.bind_balance.service import compare, sampling_sheet_replay_batches
from bindroom.settings import DEFAULT_BUDGET, EXPOSURE_LIMIT, HIGH_FIRST, TARGET_MAX


def actual_plan(sampling_sheet_desk, budget):
    sampling_sheet_capacity = sampling_sheet_desk.sampling_sheet_capacity(budget)
    choices = [propose_sampling_sheet_line(binding_card, sampling_sheet_desk.forecasts[key], sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at) for key, binding_card in sampling_sheet_desk.active_binding_cards.items()]
    return prepare_sampling_sheet(choices, sampling_sheet_capacity), sampling_sheet_capacity


@pytest.mark.parametrize('available', [0, 1, 4, DEFAULT_BUDGET, 55, 150])
def test_conservation_and_channel_balances(sampling_sheet_desk, available):
    sheet, budget = actual_plan(sampling_sheet_desk, available)
    audit = balance_sampling_sheet(sheet, budget)
    counts = Counter(item.status for item in sheet.rows)
    assert audit['counts'] == {key: counts[key] for key in ('scheduled', 'held', 'queued')}
    assert audit['spent'] + audit['unused'] == available
    assert all(x + y + z == n for x, y, z, n in zip(audit['channels_used'], audit['channels_remaining'], audit['reserved'], audit['opening']))


def test_manual_overbooking_cannot_reconcile(sampling_sheet_desk):
    schedule, sampling_sheet_capacity = actual_plan(sampling_sheet_desk, DEFAULT_BUDGET)
    bad = replace(schedule, remaining=schedule.remaining + 1)
    with pytest.raises(ValueError, match='dispatch_capacity_mismatch'):
        balance_sampling_sheet(bad, sampling_sheet_capacity)


def test_channel_debit_mismatch_is_identified(sampling_sheet_desk):
    schedule, cap = actual_plan(sampling_sheet_desk, DEFAULT_BUDGET)
    modified = replace(schedule, sampling_sheet_unused_channels=(schedule.sampling_sheet_unused_channels[0] + 1, *schedule.sampling_sheet_unused_channels[1:]))
    with pytest.raises(ValueError, match='channel_balance_mismatch:0'):
        balance_sampling_sheet(modified, cap)


def test_loss_orientation_matches_business_meaning():
    assert crack_probability_observed_risk(0) == (0 if HIGH_FIRST else TARGET_MAX)
    assert crack_probability_observed_risk(TARGET_MAX) == (TARGET_MAX if HIGH_FIRST else 0)


def test_zero_budget_has_no_realized_priority_value(sampling_sheet_desk):
    sampling_sheet_comparison = compare(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.binding_inspection_report, sampling_sheet_desk.binding_card_population.binding_inspection_holdout, sampling_sheet_desk.sampling_sheet_capacity(0))
    assert sampling_sheet_comparison.crack_probability_model.value == sampling_sheet_comparison.crack_probability_baseline.value == 0
    assert sampling_sheet_comparison.crack_probability_model.missed == sampling_sheet_comparison.crack_probability_model.exposed
    assert sampling_sheet_comparison.gained == sampling_sheet_comparison.lost == ()


def test_replay_never_compares_different_work_orders(sampling_sheet_desk):
    days = list(sampling_sheet_replay_batches(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.binding_inspection_report, sampling_sheet_desk.binding_card_population.binding_inspection_holdout, sampling_sheet_desk.sampling_sheet_capacity(4)))
    assert len(days) > 1
    for sampling_sheet_candidate, prior, outcome in days:
        assert {row.propose_sampling_sheet_line.key for row in sampling_sheet_candidate.rows} == {row.propose_sampling_sheet_line.key for row in prior.rows} == set(outcome)
        assert settle_sampling_sheet(sampling_sheet_candidate, outcome).exposed == settle_sampling_sheet(prior, outcome).exposed


def test_unpaired_actual_does_not_silently_become_zero(sampling_sheet_desk):
    sheet, _ = actual_plan(sampling_sheet_desk, DEFAULT_BUDGET)
    with pytest.raises(ValueError, match='outcome_not_matched'):
        settle_sampling_sheet(sheet, {})


def test_held_high_value_is_visible_and_never_counted_as_caught(sampling_sheet_desk):
    sheet, _ = actual_plan(sampling_sheet_desk, 0)
    pulltest_slip_outcomes = {row.propose_sampling_sheet_line.key: (TARGET_MAX if HIGH_FIRST else 0) for row in sheet.rows}
    audit = settle_sampling_sheet(sheet, pulltest_slip_outcomes)
    assert audit.held_exposure > 0
    assert audit.exposed == len(sheet.rows) == audit.missed
    assert audit.value == audit.sampling_sheet_selected == 0


def test_district_spend_reconciles_with_the_total_and_separates_waiting_exposure(sampling_sheet_desk):
    sampling_sheet = sampling_sheet_desk.sampling_sheet(4)
    totals = sampling_sheet['districts']
    assert sum(value['spent'] for value in totals.values()) == sampling_sheet['audit']['spent']
    assert sum(value['held'] for value in totals.values()) == sampling_sheet['audit']['counts']['held']
    assert sum(value['queued'] for value in totals.values()) == sampling_sheet['audit']['counts']['queued']
    assert any(value['unserved_priority'] > 0 for value in totals.values())
    for channel, sampling_sheet_consumed in enumerate(sampling_sheet['audit']['channels_used']):
        assert sum(value['channel_use'][channel] for value in totals.values()) == sampling_sheet_consumed


def test_budget_curve_is_monotonic_in_capacity_and_uses_same_order_population(sampling_sheet_desk):
    from bindroom.bind_balance.service import sampling_sheet_budget_curve
    curve = sampling_sheet_budget_curve(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.binding_inspection_report, sampling_sheet_desk.binding_card_population.binding_inspection_holdout, 25, 5)
    assert [row['budget'] for row in curve] == [0, 5, 10, 15, 20, 25]
    assert all(row['selected'] >= row['exposed'] - row['missed'] >= 0 for row in curve)
    with pytest.raises(ValueError, match='invalid_curve_range'):
        sampling_sheet_budget_curve(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.binding_inspection_report, sampling_sheet_desk.binding_card_population.binding_inspection_holdout, 0, 5)


def test_channel_accounting_has_three_independent_ledgers(sampling_sheet_desk):
    from bindroom.bind_balance.audit import sampling_sheet_channel_summary
    sampling_sheet = sampling_sheet_desk.sampling_sheet()
    binding_inspection_report = sampling_sheet_desk.sampling_sheet_channel_audit()
    total = sampling_sheet_desk.sampling_sheet_capacity(sampling_sheet['budget'])
    assert {item['channel'] for item in binding_inspection_report['channels']} == {'primary','secondary','transport'}
    assert all(item['used'] + item['remaining'] + item['reserved'] == item['opening'] for item in binding_inspection_report['channels'])
    assert [item['opening'] for item in binding_inspection_report['channels']] == list(total.sampling_sheet_channels)


def test_exposure_per_group_does_not_mix_observed_groups(sampling_sheet_desk):
    from bindroom.bind_balance.audit import crack_probability_exposure_by_group
    from bindroom.bind_probe.service import prepare_sampling_sheet, propose_sampling_sheet_line
    choices = [propose_sampling_sheet_line(row, sampling_sheet_desk.forecasts[key], sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at) for key,row in list(sampling_sheet_desk.active_binding_cards.items())[:18]]
    sheet = prepare_sampling_sheet(choices, sampling_sheet_desk.sampling_sheet_capacity(12))
    pulltest_slip_outcomes = {row.propose_sampling_sheet_line.key: 1.0 for row in sheet.rows}
    binding_inspection_report = crack_probability_exposure_by_group(sheet.rows, pulltest_slip_outcomes)
    assert sum(item['orders'] for item in binding_inspection_report.values()) == 18
    assert all(item['accepted'] <= item['orders'] for item in binding_inspection_report.values())
    assert all(-1e-6 <= item['share'] <= 1 for item in binding_inspection_report.values())
    assert sum(item['accepted'] for item in binding_inspection_report.values()) == len(sheet.sampling_sheet_selected())


def test_negative_wait_window_or_release_before_availability_is_refused():
    from bindroom.bind_balance.audit import decision_lag, order_key
    from datetime import datetime, timezone
    with pytest.raises(ValueError, match='negative_dispatch_window'):
        order_key(1, -1, 'bad')
    with pytest.raises(ValueError, match='release_before_availability'):
        decision_lag(datetime(2026,10,1,tzinfo=timezone.utc), datetime(2026,9,30,tzinfo=timezone.utc))
    assert order_key(2, 4, 'b') < order_key(1, 1, 'a')
