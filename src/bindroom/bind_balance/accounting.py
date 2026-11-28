from collections import Counter
from math import fsum

from ..settings import HIGH_FIRST, TARGET_MAX, EXPOSURE_LIMIT
from .contracts import Readout


def crack_probability_observed_risk(value):
    return value if HIGH_FIRST else TARGET_MAX - value


def balance_sampling_sheet(sampling_sheet, sampling_sheet_capacity):
    legal = ('scheduled', 'held', 'queued')
    quantities = dict.fromkeys(legal, 0)
    assigned = []
    for line in sampling_sheet.rows:
        if line.status not in quantities:
            raise ValueError('invalid_decision_status')
        quantities[line.status] += 1
        if line.status == 'scheduled':
            assigned.append(line.propose_sampling_sheet_line)
    spent = sum(item.destructive_copies for item in assigned)
    unused = sampling_sheet.remaining
    if unused < 0 or unused + spent != sampling_sheet_capacity.total:
        raise ValueError('dispatch_capacity_mismatch')
    used = [0] * len(sampling_sheet_capacity.sampling_sheet_channels)
    places = Counter()
    for item in assigned:
        places[item.print_cell] += 1
        used = [left + right for left, right in zip(used, item.sampling_sheet_resource_units, strict=True)]
    remainder = sampling_sheet.sampling_sheet_unused_channels
    protected = sampling_sheet.sampling_sheet_protected_units
    for offset, (ending, debit, hold, opening) in enumerate(zip(remainder, used, protected, sampling_sheet_capacity.sampling_sheet_channels, strict=True)):
        if ending < 0 or ending + debit + hold != opening:
            raise ValueError(f'channel_balance_mismatch:{offset}')
    if max(places.values(), default=0) > sampling_sheet_capacity.area_limit:
        raise ValueError('area_cap_mismatch')
    return {'counts': quantities, 'capacity': sampling_sheet_capacity.total, 'spent': spent, 'unused': unused,
            'channels_used': tuple(used), 'channels_remaining': remainder, 'reserved': protected, 'opening': sampling_sheet_capacity.sampling_sheet_channels}


def settle_sampling_sheet(schedule, pulltest_slip_outcomes):
    groups = {}
    matched = []
    for verdict in schedule.rows:
        note = verdict.propose_sampling_sheet_line
        if note.key not in pulltest_slip_outcomes:
            raise ValueError('outcome_not_matched')
        group = groups.setdefault(note.binding_class, {'observed': 0, 'high_risk': 0, 'caught': 0})
        group['observed'] += 1
        outcome = crack_probability_observed_risk(pulltest_slip_outcomes[note.key])
        if outcome >= EXPOSURE_LIMIT:
            group['high_risk'] += 1
            group['caught'] += verdict.status == 'scheduled'
            matched.append((verdict.status, outcome * note.print_priority))
    unserved = sum(state in ('queued', 'held') for state, _ in matched)
    protected = sum(state == 'held' for state, _ in matched)
    sampling_sheet_desk = fsum(value for state, value in matched if state == 'scheduled')
    return Readout(len(schedule.sampling_sheet_selected()), len(matched), unserved, protected, round(sampling_sheet_desk, 4), groups)


def sampling_sheet_totals(sampling_sheet):
    districts = {}
    for row in sampling_sheet.rows:
        ticket = row.propose_sampling_sheet_line
        item = districts.setdefault(ticket.print_cell, {'scheduled': 0, 'held': 0, 'queued': 0, 'unserved_priority': 0.0,
                                                 'spent': 0, 'channel_use': [0] * len(ticket.sampling_sheet_resource_units)})
        item[row.status] += 1
        if row.status == 'scheduled':
            item['spent'] += ticket.destructive_copies
            for index, cost in enumerate(ticket.sampling_sheet_resource_units):
                item['channel_use'][index] += cost
        elif row.status == 'queued':
            item['unserved_priority'] += ticket.sampling_sheet_priority
    for item in districts.values():
        item['unserved_priority'] = round(item['unserved_priority'], 4)
    return dict(sorted(districts.items()))
