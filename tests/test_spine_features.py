from dataclasses import replace

import pytest

from bindroom.spine_features.scaling import binding_card_percentile, binding_card_scale_for
from bindroom.spine_features.service import describe_crack_probability_inputs, encode_binding_card, fit_binding_card_reference
from bindroom.settings import COHORTS, SIGNALS


def test_trap_32_constant_signal_keeps_nonzero_scale():
    # TRAP-32
    name, _, minimum, maximum = SIGNALS[1]
    estimate_binding_card = binding_card_scale_for([minimum] * 10, SIGNALS[1])
    assert estimate_binding_card.span > 0
    assert estimate_binding_card.position(minimum) == 0
    assert estimate_binding_card.position(maximum) > 0
    assert estimate_binding_card.lower == minimum == estimate_binding_card.upper


def test_trap_37_missing_flag_has_its_own_feature(sampling_sheet_desk, visible):
    # TRAP-37
    ref = sampling_sheet_desk.crack_probability_model.binding_card_reference
    blank = replace(visible, values=(None, *visible.values[1:]))
    refilled = replace(visible, values=(ref.binding_card_scales[0].center, *visible.values[1:]))
    a, b = encode_binding_card(ref, blank), encode_binding_card(ref, refilled)
    assert a.vector[0] == b.vector[0] == 0
    assert a.vector[3] == 1 and b.vector[3] == 0
    assert SIGNALS[0][0] in a.missing
    assert SIGNALS[0][0] not in b.missing


def test_unknown_group_has_all_zero_one_hot(sampling_sheet_desk, visible):
    ref = sampling_sheet_desk.crack_probability_model.binding_card_reference
    row = replace(visible, binding_class='新工业区')
    binding_card_vector = encode_binding_card(ref, row)
    assert not binding_card_vector.crack_probability_known_group
    assert binding_card_vector.crack_probability_group_support == 0
    assert sum(binding_card_vector.vector[-len(COHORTS):]) == 0
    assert len(binding_card_vector.vector) == len(ref.names)


def test_fit_requires_training_data_only_and_minimum_size(sampling_sheet_desk):
    with pytest.raises(ValueError, match='too_few_training_tickets'):
        fit_binding_card_reference([sampling_sheet_desk.binding_card_population.crack_probability_training[0].binding_card])
    for field in describe_crack_probability_inputs(sampling_sheet_desk.crack_probability_model.binding_card_reference)['training_bounds'].values():
        assert field['nonmissing'] <= len(sampling_sheet_desk.binding_card_population.crack_probability_training)
        assert field['p05'] <= field['center'] <= field['p95']


def test_scale_detects_all_missing_training_column():
    field = SIGNALS[2]
    with pytest.raises(ValueError, match=f'training_signal_empty:{field[0]}'):
        binding_card_scale_for([None, None, None], field)


@pytest.mark.parametrize(('cut', 'expected'), [(0, 2), (.25, 5), (.5, 8), (.75, 10), (1, 12)])
def test_percentile_linear_interpolation(cut, expected):
    assert binding_card_percentile([8, 12, 2], cut) == expected


def test_counterfactual_preserves_other_feature_coordinates(sampling_sheet_desk, visible):
    binding_card_reference = sampling_sheet_desk.crack_probability_model.binding_card_reference
    original = encode_binding_card(binding_card_reference, visible)
    changed = encode_binding_card(binding_card_reference, visible, (0, binding_card_reference.binding_card_scales[0].center))
    assert changed.vector[0] == 0.0
    assert changed.vector[1:3] == original.vector[1:3]
    assert changed.vector[-3:] == original.vector[-3:]


def test_outside_reference_is_recorded_before_clipping(sampling_sheet_desk, visible):
    binding_card_reference = sampling_sheet_desk.crack_probability_model.binding_card_reference
    row = replace(visible, values=(1e9, visible.values[1], visible.values[2]))
    result = encode_binding_card(binding_card_reference, row)
    assert result.vector[0] == 5
    assert SIGNALS[0][0] in result.crack_probability_out_of_reference


def test_population_counts_reconcile_to_training_and_live(sampling_sheet_desk):
    binding_inspection_report = sampling_sheet_desk.binding_inspection_signal_summary()
    populations = binding_inspection_report['population']
    assert {row['signal'] for row in populations} == {field[0] for field in SIGNALS}
    for row in populations:
        assert sum(row['reference']) == len(sampling_sheet_desk.binding_card_population.crack_probability_training)
        assert sum(row['current']) == len(sampling_sheet_desk.active_binding_cards)
        assert row['missing_now'] == row['current'][-1]
        assert row['psi'] >= 0
        assert row['missing_then'] == row['reference'][-1]
    groups = binding_inspection_report['cohorts']
    assert sum(row['tickets'] for row in groups.values()) == len(sampling_sheet_desk.active_binding_cards)
    assert any(row['manual'] for row in groups.values())


def test_population_index_uses_one_frozen_bin_definition():
    from bindroom.spine_features.drift import binding_card_cutpoints, binding_card_histogram, binding_card_population_distance
    crack_probability_training = [0, 0, 1, 2, None, 1, 3]
    bins = binding_card_cutpoints(crack_probability_training)
    clean = binding_card_histogram(bins, crack_probability_training)
    drifted = binding_card_histogram(bins, [None] * len(crack_probability_training))
    assert len(clean) == len(drifted)
    assert clean[-1] == 1
    assert drifted[-1] == len(crack_probability_training)
    assert binding_card_population_distance(clean, clean) == 0
    assert binding_card_population_distance(clean, drifted) > .25
    assert binding_card_population_distance(clean, [0] * len(clean)) is None
    with pytest.raises(ValueError, match='incompatible'):
        binding_card_population_distance(clean, [1])


def test_group_dispersion_uses_shrinkage_and_names_supported_groups(sampling_sheet_desk):
    binding_inspection_report = sampling_sheet_desk.binding_inspection_signal_summary()
    spread = binding_inspection_report['cohorts']
    dispersion = __import__(f'bindroom.spine_features.service', fromlist=['dispersion_report']).dispersion_report(sampling_sheet_desk.binding_card_population)
    assert dispersion['support'] == len(sampling_sheet_desk.binding_card_population.crack_probability_training)
    assert set(dispersion['groups']) == set(sampling_sheet_desk.crack_probability_model.binding_card_reference.support)
    assert all(0 <= value['value'] < 4 for value in dispersion['groups'].values())
    assert all(value['supported'] for value in dispersion['groups'].values())
    assert dispersion['total_groups'] == len({pair.binding_card.binding_class for pair in sampling_sheet_desk.binding_card_population.crack_probability_training})


def test_dispersion_refuses_single_row_or_negative_support(sampling_sheet_desk):
    from bindroom.spine_features.dispersion import target_spread
    with pytest.raises(ValueError, match='invalid_spread_support'):
        target_spread(sampling_sheet_desk.binding_card_population.crack_probability_training, 0)
    with pytest.raises(ValueError, match='insufficient_target_rows'):
        target_spread(sampling_sheet_desk.binding_card_population.crack_probability_training[:1])


def test_group_effect_reports_counts_and_requires_live_rows(sampling_sheet_desk):
    from bindroom.crack_bayes.service import spot_effect
    chosen = next(iter(sampling_sheet_desk.active_binding_cards.values())).binding_class
    binding_inspection_report = spot_effect(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.active_binding_cards.values(), chosen)
    assert binding_inspection_report['chosen'] == chosen
    assert sum(item['rows'] for item in binding_inspection_report['groups']) == len(sampling_sheet_desk.active_binding_cards)
    assert all(item['rows'] > 0 for item in binding_inspection_report['groups'])
    with pytest.raises(ValueError, match='too_few_spot_rows'):
        spot_effect(sampling_sheet_desk.crack_probability_model, list(sampling_sheet_desk.active_binding_cards.values())[:2], chosen)
