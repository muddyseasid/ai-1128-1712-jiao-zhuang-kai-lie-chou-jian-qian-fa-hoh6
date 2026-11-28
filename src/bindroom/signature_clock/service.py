from collections import Counter
from datetime import timedelta

from .contracts import BindingCardWindowedPopulation, BindingCardEvidence, ProofCorrectionWindow
from .vintages import index_binding_cards, binding_card_first_arrival, match_pulltest_slip, pulltest_slip_index, binding_card_available_at
from ..settings import HISTORIC_SNAPSHOT_HOURS


def reconstruct_binding_card_history(binding_cards, pulltest_slips, proof_correction_window: ProofCorrectionWindow):
    historic = []
    binding_inspection_holdout = []
    live = []
    excluded = Counter()
    evidence = pulltest_slip_index(pulltest_slips)
    for key, versions in sorted(index_binding_cards(binding_cards).items()):
        original = binding_card_first_arrival(versions)
        if len({row.press_session for row in versions}) > 1:
            excluded['mixed_phase_revision'] += 1
            continue
        if original.press_session == 'current':
            row = binding_card_available_at(versions, proof_correction_window.proof_correction_frozen_at)
            if row is None:
                excluded['future_ticket'] += 1
            else:
                live.append(row)
            continue
        if original.logged_at >= proof_correction_window.binding_inspection_holdout_end:
            excluded['outside_backcheck'] += 1
            continue
        crack_probability_fitting = original.logged_at < proof_correction_window.crack_probability_fit_end
        if not crack_probability_fitting and original.logged_at < proof_correction_window.binding_inspection_holdout_start:
            excluded['embargo'] += 1
            continue
        label_cutoff = proof_correction_window.crack_probability_fit_end if crack_probability_fitting else proof_correction_window.binding_inspection_holdout_end
        at_dispatch = min(label_cutoff, original.logged_at + timedelta(hours=HISTORIC_SNAPSHOT_HOURS))
        record = binding_card_available_at(versions, at_dispatch)
        if record is None:
            excluded['snapshot_absent'] += 1
            continue
        pulltest_slip_evidence, reason = match_pulltest_slip(record, evidence, label_cutoff)
        if pulltest_slip_evidence is None:
            excluded[reason] += 1
            continue
        (historic if crack_probability_fitting else binding_inspection_holdout).append(BindingCardEvidence(record, pulltest_slip_evidence))
    sequence = lambda item: (item.binding_card.logged_at, item.binding_card.key)
    return BindingCardWindowedPopulation(tuple(sorted(historic, key=sequence)), tuple(sorted(binding_inspection_holdout, key=sequence)), tuple(live), dict(excluded), proof_correction_window)


def trace_proof_correction(binding_card_population: BindingCardWindowedPopulation, key: str):
    for role, items in [('training', binding_card_population.crack_probability_training), ('holdout', binding_card_population.binding_inspection_holdout)]:
        for pair in items:
            if pair.binding_card.key == key:
                return {
                    'role': role, 'revision': pair.binding_card.press_revision,
                    'snapshot_received': pair.binding_card.proof_received.isoformat(),
                    'receipt_received': pair.pulltest_slip.proof_received.isoformat(),
                    'known_target': pair.target,
                }
    for item in binding_card_population.active_binding_cards:
        if item.key == key:
            return {'role': 'current', 'revision': item.press_revision, 'snapshot_received': item.proof_received.isoformat()}
    return None


def binding_card_offered_versions(binding_card_population, binding_cards, key):
    sampling_sheet_selected = trace_proof_correction(binding_card_population, key)
    events = []
    for row in sorted((r for r in binding_cards if r.key == key), key=lambda item: (item.proof_received, item.press_revision)):
        if row.proof_received > binding_card_population.proof_correction_window.proof_correction_frozen_at:
            continue
        events.append({'revision': row.press_revision, 'received_at': row.proof_received.isoformat(),
                       'observed_at': row.logged_at.isoformat(), 'locked': row.proof_sealed,
                       'selected': sampling_sheet_selected is not None and sampling_sheet_selected['revision'] == row.press_revision})
    return events


def binding_card_dispatch_history(binding_card_population, binding_cards, print_cell, limit=18):
    if limit < 1 or limit > 50:
        raise ValueError('invalid_history_limit')
    candidates = sorted((row for row in binding_cards if row.press_session == 'history' and row.print_cell == print_cell),
                        key=lambda row: row.logged_at, reverse=True)
    rows = []
    for row in candidates[:limit]:
        known = next((pair for pair in (*binding_card_population.crack_probability_training, *binding_card_population.binding_inspection_holdout) if pair.binding_card.key == row.key), None)
        rows.append({'key': row.key, 'observed_at': row.logged_at.isoformat(),
                     'revision': row.press_revision, 'status': 'matured' if known else 'waiting_evidence',
                     'cohort': row.binding_class, 'impact': row.print_priority})
    return {'area': print_cell, 'rows': rows}


def compare_proof_corrections(first, second):
    if first.key != second.key:
        raise ValueError('different_work_orders')
    if second.press_revision <= first.press_revision:
        raise ValueError('revision_not_forward')
    def tracked(ticket):
        return {'area': ticket.print_cell, 'cohort': ticket.binding_class, 'demand': ticket.destructive_copies, 'impact': ticket.print_priority,
                'locked': ticket.proof_sealed, 'clearance': ticket.binder_signed, 'phase': ticket.press_session}
    prior, later = tracked(first), tracked(second)
    differences = [{'field': field, 'before': initial, 'after': later[field]}
                   for field, initial in prior.items() if initial != later[field]]
    if first.values != second.values:
        differences.append({'field': 'readings', 'before': len(first.values), 'after': len(second.values)})
    created, binding_card_received = second.logged_at - first.logged_at, second.proof_received - first.proof_received
    return {'key': first.key, 'from': first.press_revision, 'to': second.press_revision, 'changes': differences,
            'observed_gap_hours': round(created.total_seconds() / 3600, 6),
            'received_gap_hours': round(binding_card_received.total_seconds() / 3600, 6),
            'corrects_after_entry': binding_card_received > created}
