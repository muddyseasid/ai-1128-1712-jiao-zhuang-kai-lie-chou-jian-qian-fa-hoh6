from dataclasses import replace
from math import isfinite

import pytest

from bindroom.crack_bayes.service import fit, estimate_binding_card, estimate_binding_card_batch
from bindroom.settings import CLASSIFIER, SIGNALS, TARGET_MAX


def test_trap_54_batch_order_does_not_change_a_forecast(sampling_sheet_desk):
    # TRAP-54
    live = list(sampling_sheet_desk.active_binding_cards.values())
    forward = estimate_binding_card_batch(sampling_sheet_desk.crack_probability_model, live)
    reverse = {p.key: p.value for p in estimate_binding_card_batch(sampling_sheet_desk.crack_probability_model, reversed(live))}
    for binding_card, result in zip(live, forward, strict=True):
        direct = estimate_binding_card(sampling_sheet_desk.crack_probability_model, binding_card)
        assert result.key == binding_card.key
        assert result.value == pytest.approx(reverse[binding_card.key])
        assert result.value == pytest.approx(direct.value)


def test_effects_are_one_measurement_at_a_time(sampling_sheet_desk, visible):
    result = estimate_binding_card(sampling_sheet_desk.crack_probability_model, visible, attribution=True)
    assert set(label for label, _ in result.effects) == {row[1] for row in SIGNALS}
    magnitudes = [abs(delta) for _, delta in result.effects]
    assert magnitudes == sorted(magnitudes, reverse=True)
    assert all(isfinite(delta) for delta in magnitudes)


def test_model_outcomes_in_declared_units(sampling_sheet_desk):
    outputs = estimate_binding_card_batch(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.active_binding_cards.values())
    assert all(0 <= item.value <= TARGET_MAX for item in outputs)
    assert len({round(item.value, 5) for item in outputs}) >= 3
    assert all(0 <= item.crack_probability_baseline <= TARGET_MAX for item in outputs)


def test_empty_inputs_do_not_pass_to_estimator(sampling_sheet_desk):
    assert estimate_binding_card_batch(sampling_sheet_desk.crack_probability_model, []) == ()
    with pytest.raises(ValueError, match='insufficient_fit_history'):
        fit(sampling_sheet_desk.binding_card_population.crack_probability_training[:2])


def test_trap_31_nonfinite_training_target_is_rejected(sampling_sheet_desk):
    # TRAP-31
    binding_card_history = list(sampling_sheet_desk.binding_card_population.crack_probability_training[:80])
    sample = binding_card_history[0]
    binding_card_history[0] = replace(sample, pulltest_slip=replace(sample.pulltest_slip, value=float('nan')))
    with pytest.raises(ValueError, match='outcome_outside_target'):
        fit(binding_card_history)


def test_unknown_cohort_falls_back_to_pooled_value(sampling_sheet_desk, visible):
    watch = replace(visible, binding_class='未纳入校验类别')
    result = estimate_binding_card(sampling_sheet_desk.crack_probability_model, watch)
    assert result.crack_probability_baseline == sampling_sheet_desk.crack_probability_model.pooled
    assert not result.feature_evidence.crack_probability_known_group


def test_trap_51_retraining_same_frozen_window_is_reproducible(sampling_sheet_desk, visible):
    # TRAP-51
    second = fit(sampling_sheet_desk.binding_card_population.crack_probability_training)
    first_scored = estimate_binding_card(sampling_sheet_desk.crack_probability_model, visible, attribution=True)
    second_scored = estimate_binding_card(second, visible, attribution=True)
    assert first_scored.value == pytest.approx(second_scored.value)
    assert second.crack_probability_training_size == sampling_sheet_desk.crack_probability_model.crack_probability_training_size
    assert second.binding_card_reference.binding_card_scales == sampling_sheet_desk.crack_probability_model.binding_card_reference.binding_card_scales


def test_probe_keeps_units_and_respects_contract(sampling_sheet_desk, sampling_sheet_eligible):
    from bindroom.crack_bayes.service import crack_probability_sensitivity
    result = crack_probability_sensitivity(sampling_sheet_desk.crack_probability_model, sampling_sheet_eligible)
    assert result['base'] == estimate_binding_card(sampling_sheet_desk.crack_probability_model, sampling_sheet_eligible).value
    assert result['key'] == sampling_sheet_eligible.key
    for series, (_, name, low, high), measured in zip(result['signals'], SIGNALS, sampling_sheet_eligible.values, strict=True):
        assert series['signal'] == name
        if measured is None:
            assert not series['samples']
            assert series['swing'] is None
            continue
        assert len(series['samples']) == 4
        for sample in series['samples']:
            assert low <= sample['value'] <= high
            assert 0 <= sample['forecast'] <= TARGET_MAX
            assert sample['shift'] == pytest.approx(sample['forecast'] - result['base'], abs=1e-5)


@pytest.mark.parametrize('fraction', [-1, 0, .51, float('nan')])
def test_probe_rejects_out_of_contract_perturbation(sampling_sheet_desk, sampling_sheet_eligible, fraction):
    from bindroom.crack_bayes.service import crack_probability_sensitivity
    with pytest.raises(ValueError, match='invalid_perturbation_fraction'):
        crack_probability_sensitivity(sampling_sheet_desk.crack_probability_model, sampling_sheet_eligible, (fraction,))


def test_worst_case_list_never_claims_cases_where_baseline_was_better(sampling_sheet_desk):
    from bindroom.crack_bayes.service import worst_cases
    results = worst_cases(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.binding_card_population.binding_inspection_holdout)
    assert len(results) <= 6
    assert all(row['miss'] > 0 for row in results)
    assert [row['miss'] for row in results] == sorted((row['miss'] for row in results), reverse=True)
    assert all(row['miss'] == round(abs(row['residual']), 3) for row in results)
    with pytest.raises(ValueError, match='invalid_failure_limit'):
        worst_cases(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.binding_card_population.binding_inspection_holdout, 0)


def test_no_fabricated_spot_group_is_accepted(sampling_sheet_desk):
    from bindroom.crack_bayes.service import spot_effect
    from bindroom.crack_bayes.spotcheck import group_effect
    with pytest.raises(ValueError, match='unknown_spot_group'):
        group_effect(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.active_binding_cards.values(), '不存在的分类')
    binding_inspection_report = spot_effect(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.active_binding_cards.values(), next(iter(sampling_sheet_desk.active_binding_cards.values())).binding_class)
    assert all(isinstance(item['mean_shift'], float) for item in binding_inspection_report['groups'])
