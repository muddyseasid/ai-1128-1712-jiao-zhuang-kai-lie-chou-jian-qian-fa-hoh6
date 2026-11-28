from dataclasses import replace

import pytest

from bindroom.crack_bayes.service import estimate_binding_card
from bindroom.pulltest_replay.service import replay_sampling_sheet, review_crack_probability
from bindroom.pulltest_replay.validation import crack_probability_calibration_bins, crack_probability_error_band, loss
from bindroom.settings import CLASSIFIER, QUANTILE, TARGET_MAX


def test_trap_44_empty_reliability_bins_have_no_fake_zero(sampling_sheet_desk):
    # TRAP-44
    calibration = crack_probability_calibration_bins([])
    assert len(calibration) == 5
    assert all(item['size'] == 0 for item in calibration)
    assert all(item['predicted'] is None and item['observed'] is None for item in calibration)
    assert sum(item['size'] for item in sampling_sheet_desk.binding_inspection_report.reliability) == len(sampling_sheet_desk.binding_card_population.binding_inspection_holdout)


def test_sample_too_small_for_release_quality(sampling_sheet_desk, visible):
    tiny = replay_sampling_sheet(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.binding_card_population.binding_inspection_holdout[:2])
    assert not tiny.usable
    assert tiny.reason == 'holdout_too_small'
    assert tiny.overall.count == 2
    binding_inspection = review_crack_probability(visible, estimate_binding_card(sampling_sheet_desk.crack_probability_model, visible), tiny)
    assert binding_inspection.fallback
    assert 0 <= binding_inspection.lower <= binding_inspection.chosen <= binding_inspection.upper <= TARGET_MAX


def test_trap_43_unknown_cohort_cannot_be_automatically_dispatched(sampling_sheet_desk, visible):
    # TRAP-43
    unknown = replace(visible, binding_class='迁入待验')
    crack_probability = estimate_binding_card(sampling_sheet_desk.crack_probability_model, unknown)
    result = review_crack_probability(unknown, crack_probability, sampling_sheet_desk.binding_inspection_report)
    assert result.requires_review
    assert result.fallback == 'unknown_or_sparse_cohort'
    assert result.chosen == crack_probability.crack_probability_baseline


def test_two_missing_signals_route_to_manual_review(sampling_sheet_desk, sampling_sheet_eligible):
    binding_card = replace(sampling_sheet_eligible, values=(None, None, sampling_sheet_eligible.values[-1]))
    crack_probability = estimate_binding_card(sampling_sheet_desk.crack_probability_model, binding_card)
    evidence = review_crack_probability(binding_card, crack_probability, sampling_sheet_desk.binding_inspection_report)
    assert evidence.fallback == 'insufficient_readings'
    assert evidence.requires_review is True


def test_report_compares_against_the_same_holdout(sampling_sheet_desk):
    backtest = sampling_sheet_desk.binding_inspection_report
    assert sum(group.count for group in backtest.groups.values()) == backtest.overall.count
    assert backtest.overall.crack_probability_error >= 0
    assert backtest.overall.crack_probability_baseline_error > 0
    assert backtest.usable
    assert backtest.overall.crack_probability_error < backtest.overall.crack_probability_baseline_error


def test_non_symmetric_quantile_loss_or_symmetric_baseline():
    under, over = loss(1.0, .5), loss(.5, 1.0)
    if QUANTILE is None:
        assert under == over == (.25 if CLASSIFIER else .5)
    else:
        assert under == pytest.approx(.425)
        assert over == pytest.approx(.075)


def test_uncertainty_band_uses_order_statistic():
    assert crack_probability_error_band([]) is None
    assert crack_probability_error_band([7, 1, 4, 2], .5) == 4
    assert crack_probability_error_band([.2], .9) == .2


def test_extreme_probabilities_land_in_last_bin(sampling_sheet_desk, visible):
    predicted = replace(estimate_binding_card(sampling_sheet_desk.crack_probability_model, visible), value=TARGET_MAX)
    bins = crack_probability_calibration_bins([(TARGET_MAX, predicted)])
    assert bins[-1]['size'] == 1
    assert bins[-1]['observed'] == TARGET_MAX
    assert bins[-1]['predicted'] == TARGET_MAX


def test_replace_gate_names_each_blocker_instead_of_boole(sampling_sheet_desk):
    from bindroom.pulltest_replay.service import imprint_book_eligibility
    assert not imprint_book_eligibility(sampling_sheet_desk.binding_inspection_report)['blocked']
    weak = replace(sampling_sheet_desk.binding_inspection_report, overall=replace(sampling_sheet_desk.binding_inspection_report.overall, crack_probability_error=sampling_sheet_desk.binding_inspection_report.overall.crack_probability_baseline_error + 1))
    gate = imprint_book_eligibility(weak)
    assert gate['blocked'] and 'model_worse_than_historical_baseline' in gate['reasons']
    assert gate['count'] == weak.overall.count
    assert gate['model_loss'] == weak.overall.crack_probability_error
    assert gate['baseline_loss'] == weak.overall.crack_probability_baseline_error
