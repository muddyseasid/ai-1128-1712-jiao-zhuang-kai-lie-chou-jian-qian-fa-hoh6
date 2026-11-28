from dataclasses import replace
from datetime import timedelta

import pytest

from bindroom.bind_probe.contracts import SamplingSheetCapacity, SamplingSheetCandidate
from bindroom.bind_probe.domain import sampling_sheet_eligibility, sampling_sheet_protected_units
from bindroom.bind_probe.service import prepare_sampling_sheet, propose_sampling_sheet_line
from bindroom.settings import CHANNEL_LIMITS


def job(key, print_cell='东区', sampling_sheet_priority=4, cost=(1, 1, 1), destructive_copies=1, gate=None):
    return SamplingSheetCandidate(key, print_cell, 'fixture-group', cost, destructive_copies, sampling_sheet_priority, gate, '验证申请', 8, 2)


def test_protected_receipts_hold_even_under_large_budget(sampling_sheet_desk):
    sampling_sheet = sampling_sheet_desk.sampling_sheet(150)
    decisions = {item['key']: item for item in sampling_sheet['rows']}
    protected = [row for row in sampling_sheet_desk.active_binding_cards.values() if row.proof_sealed]
    assert protected
    for row in protected:
        assert decisions[row.key]['status'] == 'held'
        assert decisions[row.key]['reason'] == 'custody_locked'


def test_zero_budget_only_queues_eligible_rows(sampling_sheet_desk):
    document = sampling_sheet_desk.sampling_sheet(0)
    assert document['audit']['spent'] == 0
    assert document['audit']['counts']['scheduled'] == 0
    assert document['audit']['counts']['held'] > 0
    assert document['audit']['counts']['queued'] > 0
    assert all(row['reason'] == 'budget_exhausted' for row in document['rows'] if row['status'] == 'queued')


def test_shared_area_quota_prevents_same_area_from_occupying_every_slot():
    rows = [job('C', print_cell='西区'), job('A'), job('B')]
    sheet = prepare_sampling_sheet(rows, SamplingSheetCapacity(5, (6, 6, 6), 1))
    decisions = {row.propose_sampling_sheet_line.key: row for row in sheet.rows}
    assert decisions['A'].status == decisions['C'].status == 'scheduled'
    assert decisions['B'].reason == 'area_limit'
    assert sheet.remaining == 3


def test_trap_19_priority_is_order_independent():
    # TRAP-19
    before = [job('B'), job('D', sampling_sheet_priority=10), job('A')]
    cap = SamplingSheetCapacity(2, (6, 6, 6), 3)
    a, b = prepare_sampling_sheet(before, cap), prepare_sampling_sheet(list(reversed(before)), cap)
    assert a == b
    assert [r.propose_sampling_sheet_line.key for r in a.sampling_sheet_selected()] == ['D', 'A']


def test_failed_channel_does_not_partially_debit_other_channels():
    cap = SamplingSheetCapacity(9, (4, 0, 5), 3)
    impossible = job('X', sampling_sheet_priority=9, cost=(3, 1, 0))
    sampling_sheet_possible = job('Y', sampling_sheet_priority=1, cost=(2, 0, 1))
    sheet = prepare_sampling_sheet([impossible, sampling_sheet_possible], cap)
    assert sheet.rows[0].reason == 'channel_exhausted:1'
    assert sheet.rows[1].status == 'scheduled'
    assert sheet.remaining == 8
    assert all(balance >= 0 for balance in sheet.sampling_sheet_unused_channels)


def test_duplicate_work_order_is_rejected_without_returning_partial_plan():
    with pytest.raises(ValueError, match='duplicate_dispatch_key'):
        prepare_sampling_sheet([job('same'), job('same', print_cell='西区')], SamplingSheetCapacity(10, (10, 10, 10), 2))


def test_due_at_exact_freeze_is_hold(sampling_sheet_desk, sampling_sheet_eligible):
    review = sampling_sheet_desk.forecasts[sampling_sheet_eligible.key]
    due = replace(sampling_sheet_eligible, press_closes=sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at)
    result = propose_sampling_sheet_line(due, review, sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at)
    assert result.sampling_sheet_hours_left == 0
    assert result.sampling_sheet_hold_reason == 'missed_window'


def test_contract_cannot_reserve_more_than_exists():
    for limit in [(0, 0, 0), CHANNEL_LIMITS]:
        reserve = sampling_sheet_protected_units(SamplingSheetCapacity(30, limit, 4))
        assert len(reserve) == len(limit)
        assert all(0 <= amount <= count for amount, count in zip(reserve, limit))


def test_domain_constraint_is_seen_from_plan_evidence(sampling_sheet_desk):
    for entry in sampling_sheet_desk.sampling_sheet()['rows']:
        row = sampling_sheet_desk.active_binding_cards[entry['key']]
        hours = (row.press_closes - sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at).total_seconds() / 3600
        sampling_sheet_resource_units, hold, rule, weight = sampling_sheet_eligibility(row, hours)
        assert sampling_sheet_resource_units == entry['costs']
        assert rule == entry['rule']
        assert weight > 0


def test_budget_alternative_reports_exactly_the_added_and_removed_work_orders(sampling_sheet_desk):
    before, after = sampling_sheet_desk.sampling_sheet(0), sampling_sheet_desk.sampling_sheet(25)
    net = sampling_sheet_desk.alternatives(0, 25)
    existing = {x['key'] for x in before['rows'] if x['status'] == 'scheduled'}
    upcoming = {x['key'] for x in after['rows'] if x['status'] == 'scheduled'}
    assert set(net['in']) == upcoming - existing
    assert set(net['out']) == existing - upcoming
    assert net['before_scheduled'] == len(existing)
    assert net['after_scheduled'] == len(upcoming)
    proof_sealed = {x['key'] for x in before['rows'] if x['reason'] == 'custody_locked'}
    assert not proof_sealed.intersection(row['key'] for row in net['changes'])
    assert not sampling_sheet_desk.alternatives(25,25)['changes']


def test_unmet_orders_reference_a_real_accepted_order_not_an_imaginary_slot():
    from bindroom.bind_probe.service import sampling_sheet_unmet
    rows = [job('accepted', print_cell='东区', sampling_sheet_priority=9, cost=(1, 2, 3)), job('waiting', print_cell='东区', sampling_sheet_priority=2, cost=(1, 1, 0))]
    sampling_sheet = prepare_sampling_sheet(rows, SamplingSheetCapacity(1, (6, 6, 6), 2))
    blocked = sampling_sheet_unmet(rows, sampling_sheet)
    assert len(blocked) == 1
    assert blocked[0]['blocked'] == 'waiting'
    assert blocked[0]['used'] == 'accepted'
    assert blocked[0]['priority_gap'] > 0
    assert work_order_balance(sampling_sheet) == SamplingSheetCapacity(1, (6, 6, 6), 2).total


def work_order_balance(sampling_sheet):
    return sum(row.propose_sampling_sheet_line.destructive_copies for row in sampling_sheet.sampling_sheet_selected()) + sampling_sheet.remaining
