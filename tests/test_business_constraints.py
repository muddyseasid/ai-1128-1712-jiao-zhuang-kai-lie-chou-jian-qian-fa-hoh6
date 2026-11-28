from dataclasses import replace
from datetime import timedelta

import pytest

from bindroom.bind_probe.domain import sampling_sheet_eligibility
from bindroom.bind_probe.service import propose_sampling_sheet_line
from bindroom.settings import COHORTS


@pytest.mark.parametrize('case', ((1, (141, 24, 160), 10, 'adhesive_temperature_hold', (2, 2, 1)), (1, (143, 24, 160), 10, None, (2, 2, 1))))
def test_specific_domain_transition(case, sampling_sheet_desk, sampling_sheet_eligible):
    group, values, remaining, expected_hold, expected_channels = case
    due = sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at + timedelta(hours=remaining)
    row = replace(sampling_sheet_eligible, binding_class=COHORTS[group], values=values, destructive_copies=3,
                  proof_sealed=False, binder_signed=True, press_closes=due)
    sampling_sheet_channels, hold, rule, multiplier = sampling_sheet_eligibility(row, remaining)
    assert sampling_sheet_channels == expected_channels
    assert hold == expected_hold
    assert rule.strip()
    assert multiplier > 0
    dispatched = propose_sampling_sheet_line(row, sampling_sheet_desk.forecasts[sampling_sheet_eligible.key], sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at)
    assert dispatched.sampling_sheet_resource_units == expected_channels
    assert dispatched.sampling_sheet_hold_reason == expected_hold
    assert dispatched.rule == rule
    assert dispatched.sampling_sheet_hours_left == remaining


def test_domain_hold_cannot_consume_capacity(sampling_sheet_desk, sampling_sheet_eligible):
    from bindroom.bind_probe.service import prepare_sampling_sheet
    config = sampling_sheet_desk.sampling_sheet_capacity(80)
    group, values, hours, hold, _ = (1, (141, 24, 160), 10, 'adhesive_temperature_hold', (2, 2, 1))
    binding_card = replace(sampling_sheet_eligible, binding_class=COHORTS[group], values=values, destructive_copies=3,
                      proof_sealed=False, binder_signed=True,
                      press_closes=sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at + timedelta(hours=hours))
    binding_inspection = sampling_sheet_desk.forecasts[sampling_sheet_eligible.key]
    job = propose_sampling_sheet_line(binding_card, binding_inspection, sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at)
    decision = prepare_sampling_sheet([job], config)
    assert decision.rows[0].reason == hold
    assert decision.rows[0].status == 'held'
    assert decision.remaining == config.total
    assert tuple(a+b for a,b in zip(decision.sampling_sheet_unused_channels,decision.sampling_sheet_protected_units)) == config.sampling_sheet_channels
