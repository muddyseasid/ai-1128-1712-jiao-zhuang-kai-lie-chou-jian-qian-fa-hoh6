from .contracts import SamplingSheet, SamplingSheetCapacity, SamplingSheetLine, SamplingSheetCandidate
from .domain import sampling_sheet_eligibility, prioritize, sampling_sheet_protected_units
from ..settings import MAX_AREA_SHARES


def propose_sampling_sheet_line(binding_card, binding_inspection, proof_correction_frozen_at, crack_probability_baseline=None):
    remaining = (binding_card.press_closes - proof_correction_frozen_at).total_seconds() / 3600
    sampling_sheet_resource_units, local_hold, rule, multiplier = sampling_sheet_eligibility(binding_card, remaining)
    sampling_sheet_protective_hold = ('custody_locked' if binding_card.proof_sealed else 'missing_clearance' if not binding_card.binder_signed
                       else 'missed_window' if remaining <= 0 else 'requires_evidence' if binding_inspection.requires_review
                       else local_hold)
    effect = binding_inspection.action_risk if crack_probability_baseline is None else crack_probability_baseline
    sampling_sheet_priority = prioritize(binding_card, remaining, sampling_sheet_resource_units, effect, multiplier)
    return SamplingSheetCandidate(binding_card.key, binding_card.print_cell, binding_card.binding_class, sampling_sheet_resource_units, binding_card.destructive_copies, sampling_sheet_priority,
                  sampling_sheet_protective_hold, rule, round(remaining, 2), binding_card.print_priority)


def _resources_for(propose_sampling_sheet_line):
    yield 'budget_exhausted', propose_sampling_sheet_line.destructive_copies
    for channel_id, request in enumerate(propose_sampling_sheet_line.sampling_sheet_resource_units):
        yield f'channel_exhausted:{channel_id}', request
    yield ('area_limit', propose_sampling_sheet_line.print_cell), 1
    if propose_sampling_sheet_line.binding_class in MAX_AREA_SHARES:
        yield ('cohort_limit', propose_sampling_sheet_line.binding_class), 1


def prepare_sampling_sheet(sampling_sheet_candidates, sampling_sheet_capacity):
    lots = sorted(sampling_sheet_candidates, key=lambda lot: (-lot.sampling_sheet_priority, lot.sampling_sheet_hours_left, lot.key))
    if len({lot.key for lot in lots}) < len(lots):
        raise ValueError('duplicate_dispatch_key')
    secured = sampling_sheet_protected_units(sampling_sheet_capacity)
    resource_book = {'budget_exhausted': sampling_sheet_capacity.total}
    dimensions = tuple(f'channel_exhausted:{i}' for i in range(len(secured)))
    for channel, opening, protected in zip(dimensions, sampling_sheet_capacity.sampling_sheet_channels, secured, strict=True):
        resource_book[channel] = opening - protected
    resource_book.update({('area_limit', lot.print_cell): sampling_sheet_capacity.area_limit for lot in lots})
    resource_book.update({('cohort_limit', group): quota for group, quota in MAX_AREA_SHARES.items()})
    sampling_sheet_items = []
    for lot in lots:
        if lot.sampling_sheet_hold_reason:
            sampling_sheet_items.append(SamplingSheetLine(lot, 'held', lot.sampling_sheet_hold_reason))
            continue
        requested = dict(_resources_for(lot))
        overdrawn = {code for code, quantity in requested.items() if quantity > resource_book[code]}
        # Warehouse stock is never promised when the global allowance is exhausted.
        denial = next((code for code in ('budget_exhausted', ('cohort_limit', lot.binding_class),
                                        ('area_limit', lot.print_cell), *dimensions) if code in overdrawn), None)
        if denial is not None:
            reason = denial[0] if isinstance(denial, tuple) else denial
            sampling_sheet_items.append(SamplingSheetLine(lot, 'queued', reason))
        else:
            for code, quantity in requested.items():
                resource_book[code] -= quantity
            sampling_sheet_items.append(SamplingSheetLine(lot, 'scheduled', 'assigned'))
    final_stock = tuple(resource_book[channel] for channel in dimensions)
    return SamplingSheet(tuple(sampling_sheet_items), resource_book['budget_exhausted'], final_stock, secured)


def scenario(sampling_sheet_candidates, regular: SamplingSheetCapacity, amended: SamplingSheetCapacity):
    original, proposed = prepare_sampling_sheet(sampling_sheet_candidates, regular), prepare_sampling_sheet(sampling_sheet_candidates, amended)
    crack_probability_baseline = {row.propose_sampling_sheet_line.key: row for row in original.rows}
    moved = []
    for row in proposed.rows:
        before = crack_probability_baseline[row.propose_sampling_sheet_line.key]
        if (before.status, before.reason) == (row.status, row.reason):
            continue
        moved.append({'key': row.propose_sampling_sheet_line.key, 'area': row.propose_sampling_sheet_line.print_cell,
                      'was': before.status, 'now': row.status, 'before_reason': before.reason,
                      'new_reason': row.reason, 'demand': row.propose_sampling_sheet_line.destructive_copies})
    return {
        'initial': regular.total, 'proposed': amended.total, 'changes': moved,
        'before_scheduled': len(original.sampling_sheet_selected()), 'after_scheduled': len(proposed.sampling_sheet_selected()),
        'in': [row['key'] for row in moved if row['now'] == 'scheduled' and row['was'] != 'scheduled'],
        'out': [row['key'] for row in moved if row['now'] != 'scheduled' and row['was'] == 'scheduled'],
    }


def sampling_sheet_unmet(sampling_sheet_candidates, sampling_sheet):
    accepted = {row.propose_sampling_sheet_line.key: row for row in sampling_sheet.rows}
    findings = []
    for item in sorted(sampling_sheet_candidates, key=lambda ticket: (-ticket.sampling_sheet_priority, ticket.key)):
        if accepted[item.key].status == 'scheduled':
            continue
        for nearby in sampling_sheet_candidates:
            if nearby.key == item.key or nearby.print_cell != item.print_cell or accepted[nearby.key].status != 'scheduled':
                continue
            if nearby.sampling_sheet_priority > item.sampling_sheet_priority and item.sampling_sheet_resource_units[2] < nearby.sampling_sheet_resource_units[2]:
                findings.append({'blocked': item.key, 'used': nearby.key, 'area': nearby.print_cell,
                                 'priority_gap': round(nearby.sampling_sheet_priority - item.sampling_sheet_priority, 4),
                                 'channel_gap': [used - blocked for used, blocked in zip(nearby.sampling_sheet_resource_units, item.sampling_sheet_resource_units)]})
                break
    return findings[:20]
