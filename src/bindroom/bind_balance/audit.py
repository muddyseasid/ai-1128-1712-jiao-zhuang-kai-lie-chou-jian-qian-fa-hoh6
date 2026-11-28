from collections import defaultdict
from math import fsum


def sampling_sheet_channel_summary(sampling_sheet):
    opening = sampling_sheet.sampling_sheet_unused_channels
    if len(opening) != 3:
        raise ValueError('unexpected_channel_count')
    accepted = sampling_sheet.sampling_sheet_selected()
    used = [sum(row.propose_sampling_sheet_line.sampling_sheet_resource_units[index] for row in accepted) for index in range(3)]
    result = []
    for index, name in enumerate(('primary', 'secondary', 'transport')):
        left = opening[index]
        result.append({'channel': name, 'used': used[index], 'reserved': sampling_sheet.sampling_sheet_protected_units[index],
                       'remaining': left, 'opening': used[index] + left + sampling_sheet.sampling_sheet_protected_units[index]})
    return result


def order_key(sampling_sheet_priority, hours, key):
    if hours < 0:
        raise ValueError('negative_dispatch_window')
    return (-sampling_sheet_priority, hours, key)


def crack_probability_exposure_by_group(rows, pulltest_slip_outcomes):
    groups = defaultdict(list)
    for row in rows:
        if row.propose_sampling_sheet_line.key not in pulltest_slip_outcomes:
            raise ValueError('outcome_not_matched')
        groups[row.propose_sampling_sheet_line.binding_class].append((row.status, pulltest_slip_outcomes[row.propose_sampling_sheet_line.key], row.propose_sampling_sheet_line.print_priority))
    result = {}
    for name, values in groups.items():
        total = len(values)
        accepted = sum(status == 'scheduled' for status, _, _ in values)
        weighted = fsum(risk * print_priority for status, risk, print_priority in values if status == 'scheduled')
        result[name] = {'orders': total, 'accepted': accepted,
                        'share': round(accepted / total, 5),
                        'weighted_risk': round(weighted, 3)}
    return result


def decision_lag(first_available, released_at):
    if released_at < first_available:
        raise ValueError('release_before_availability')
    return round((released_at - first_available).total_seconds() / 3600, 4)
