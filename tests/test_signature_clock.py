from dataclasses import replace
from datetime import timedelta

import pytest

from bindroom.bind_lot_cards.contracts import PulltestSlip
from bindroom.bind_lot_cards.service import load_binding_card_packet
from bindroom.signature_clock.contracts import ProofCorrectionWindow
from bindroom.signature_clock.service import reconstruct_binding_card_history
from bindroom.workflow import ROOT


def test_trap_41_future_revision_is_not_visible(sampling_sheet_desk, visible):
    # TRAP-41
    later = replace(visible, press_revision=visible.press_revision + 1, proof_received=sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at + timedelta(seconds=1))
    result = reconstruct_binding_card_history([visible, later], [], sampling_sheet_desk.proof_correction_window)
    assert result.active_binding_cards == (visible,)
    now = replace(later, proof_received=sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at)
    result = reconstruct_binding_card_history([visible, now], [], sampling_sheet_desk.proof_correction_window)
    assert result.active_binding_cards == (now,)


def test_trap_42_training_label_at_cutoff_is_mature(sampling_sheet_desk):
    # TRAP-42
    sample = sampling_sheet_desk.binding_card_population.crack_probability_training[2]
    edge = replace(sample.pulltest_slip, proof_received=sampling_sheet_desk.proof_correction_window.crack_probability_fit_end)
    future = replace(edge, proof_received=edge.proof_received + timedelta(microseconds=1))
    visible = reconstruct_binding_card_history([sample.binding_card], [edge], sampling_sheet_desk.proof_correction_window)
    excluded = reconstruct_binding_card_history([sample.binding_card], [future], sampling_sheet_desk.proof_correction_window)
    assert visible.crack_probability_training[0].pulltest_slip == edge
    assert not excluded.crack_probability_training
    assert excluded.excluded == {'late_receipt': 1}


def test_training_and_holdout_partition_disjoint(sampling_sheet_desk):
    binding_class = sampling_sheet_desk.binding_card_population
    assert not {p.binding_card.key for p in binding_class.crack_probability_training} & {p.binding_card.key for p in binding_class.binding_inspection_holdout}
    assert max(p.binding_card.logged_at for p in binding_class.crack_probability_training) < sampling_sheet_desk.proof_correction_window.crack_probability_fit_end
    assert min(p.binding_card.logged_at for p in binding_class.binding_inspection_holdout) >= sampling_sheet_desk.proof_correction_window.binding_inspection_holdout_start
    for pair in binding_class.crack_probability_training:
        assert pair.pulltest_slip.proof_received <= sampling_sheet_desk.proof_correction_window.crack_probability_fit_end
        assert pair.pulltest_slip.pulltest_slip_confirmed_at > pair.binding_card.logged_at


def test_trap_23_embargo_membership_is_half_open(sampling_sheet_desk, visible):
    # TRAP-23
    embargo = sampling_sheet_desk.proof_correction_window.crack_probability_fit_end
    historical = replace(visible, press_session='history', logged_at=embargo, proof_received=embargo)
    result = reconstruct_binding_card_history([historical], [], sampling_sheet_desk.proof_correction_window)
    assert result.excluded == {'embargo': 1}
    next_phase = replace(historical, logged_at=sampling_sheet_desk.proof_correction_window.binding_inspection_holdout_start,
                         proof_received=sampling_sheet_desk.proof_correction_window.binding_inspection_holdout_start)
    assert reconstruct_binding_card_history([next_phase], [], sampling_sheet_desk.proof_correction_window).excluded == {'no_receipt': 1}


def test_conflicting_outcomes_not_picked_by_input_order(sampling_sheet_desk):
    pair = sampling_sheet_desk.binding_card_population.crack_probability_training[4]
    a, b = pair.pulltest_slip, replace(pair.pulltest_slip, value=pair.pulltest_slip.value + 1)
    x = reconstruct_binding_card_history([pair.binding_card], [a, b], sampling_sheet_desk.proof_correction_window)
    y = reconstruct_binding_card_history([pair.binding_card], [b, a], sampling_sheet_desk.proof_correction_window)
    assert not x.crack_probability_training and not y.crack_probability_training
    assert x.excluded == y.excluded == {'conflicting_receipts': 1}


def test_no_cross_phase_revision_can_promote_a_work_order(sampling_sheet_desk, visible):
    wrong_phase = replace(visible, press_revision=2, press_session='history')
    result = reconstruct_binding_card_history([visible, wrong_phase], [], sampling_sheet_desk.proof_correction_window)
    assert not result.active_binding_cards
    assert result.excluded == {'mixed_phase_revision': 1}


def test_point_in_time_evidence_does_not_read_the_reinspection(sampling_sheet_desk):
    binding_card_intake, pulltest_slips, _ = load_binding_card_packet(ROOT / 'sample_data')
    pair = next(row for row in sampling_sheet_desk.binding_card_population.crack_probability_training if any(r.key == row.binding_card.key and r.press_revision == 2 for r in binding_card_intake.records))
    active_binding_cards = sampling_sheet_desk.detail(pair.binding_card.key)['evidence']
    assert active_binding_cards['revision'] == 1
    assert active_binding_cards['known_target'] == pair.pulltest_slip.value
    assert active_binding_cards['role'] == 'training'


def test_naive_or_inverted_window_refused(sampling_sheet_desk):
    proof_correction_window = sampling_sheet_desk.proof_correction_window
    with pytest.raises(ValueError, match='window_order'):
        ProofCorrectionWindow(proof_correction_window.binding_inspection_holdout_end, proof_correction_window.binding_inspection_holdout_start, proof_correction_window.proof_correction_frozen_at, 5)
    with pytest.raises(ValueError, match='window_timezone_required'):
        replace(proof_correction_window, proof_correction_frozen_at=proof_correction_window.proof_correction_frozen_at.replace(tzinfo=None))


def test_area_history_excludes_future_and_unlabelled_orders(sampling_sheet_desk):
    from bindroom.signature_clock.service import binding_card_dispatch_history
    print_cell = next(iter(sorted({row.print_cell for row in sampling_sheet_desk.active_binding_cards.values()})))
    before = binding_card_dispatch_history(sampling_sheet_desk.binding_card_population, sampling_sheet_desk.binding_card_intake.records, print_cell)
    assert before['area'] == print_cell
    assert before['rows']
    for row in before['rows']:
        assert row['observed_at'] < sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at.isoformat()
        assert row['status'] in {'matured', 'waiting_evidence'}
    with pytest.raises(ValueError, match='invalid_history_limit'):
        binding_card_dispatch_history(sampling_sheet_desk.binding_card_population, sampling_sheet_desk.binding_card_intake.records, print_cell, 0)


def test_revision_diff_does_not_invent_an_unseen_revision(sampling_sheet_desk):
    from bindroom.signature_clock.service import compare_proof_corrections
    second = next(row for row in sampling_sheet_desk.binding_card_intake.records if row.press_revision>1)
    first = next(row for row in sampling_sheet_desk.binding_card_intake.records if row.key==second.key and row.press_revision==1)
    result = compare_proof_corrections(first, second)
    assert result['key'] == first.key
    assert result['to'] > result['from']
    assert any(item['field']=='impact' for item in result['changes'])
    assert result['received_gap_hours'] == pytest.approx((second.proof_received-first.proof_received).total_seconds()/3600)
    with pytest.raises(ValueError, match='revision_not_forward'):
        compare_proof_corrections(second, first)
    with pytest.raises(ValueError, match='different_work_orders'):
        other = next(row for row in sampling_sheet_desk.binding_card_intake.records if row.key!=first.key and row.press_revision==1)
        compare_proof_corrections(first, replace(other, press_revision=2))
