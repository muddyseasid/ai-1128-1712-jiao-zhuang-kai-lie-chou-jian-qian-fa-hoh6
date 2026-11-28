from collections import defaultdict


def index_binding_cards(binding_cards):
    ledger = defaultdict(list)
    for item in binding_cards:
        ledger[item.key].append(item)
    for entries in ledger.values():
        entries.sort(key=lambda item: item.press_revision, reverse=True)
    return ledger


def binding_card_available_at(versions, moment):
    for sampling_sheet_candidate in versions:
        if sampling_sheet_candidate.proof_received <= moment and sampling_sheet_candidate.logged_at <= moment:
            return sampling_sheet_candidate
    return None


def binding_card_first_arrival(versions):
    return min(versions, key=lambda item: (item.proof_received, item.press_revision))


def pulltest_slip_index(pulltest_slips):
    ledger = defaultdict(list)
    for result in pulltest_slips:
        ledger[result.key, result.press_revision].append(result)
    return {key: sorted(values, key=lambda item: (item.proof_received, item.pulltest_slip_confirmed_at, item.value))
            for key, values in ledger.items()}


def match_pulltest_slip(record, results, horizon):
    sampling_sheet_candidates = results.get(record.binding_card_identity)
    if sampling_sheet_candidates is None:
        return None, 'no_receipt'
    arrived = [item for item in sampling_sheet_candidates if item.proof_received <= horizon]
    if not arrived:
        return None, 'late_receipt'
    valid = [item for item in arrived if item.pulltest_slip_confirmed_at > record.logged_at]
    if not valid:
        return None, 'premature_receipt'
    if len({item.value for item in valid}) != 1:
        return None, 'conflicting_receipts'
    return valid[-1], None
