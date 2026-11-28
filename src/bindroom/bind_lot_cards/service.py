from collections import Counter
import csv
from io import StringIO
from pathlib import Path

from .contracts import BindingCardIntake, BindingCardRejection
from .csvio import READING_FIELDS, RECEIPT_FIELDS, binding_card_csv_stream, inbound_key, parse_pulltest_slip, parse_binding_card, binding_card_layout_matches


def _packet_lines(text, fields, conversion, label, exceptions):
    incoming = binding_card_csv_stream(StringIO(text), fields)
    try:
        for entry in incoming:
            try:
                if binding_card_layout_matches(entry):
                    yield incoming.line_num, conversion(entry)
                else:
                    raise ValueError('invalid_columns')
            except ValueError as error:
                exceptions[incoming.line_num] = BindingCardRejection(incoming.line_num, inbound_key(entry), str(error))
    except csv.Error as error:
        raise ValueError(f'{label} at line {incoming.line_num}') from error


def import_binding_cards(text):
    proof_correction_conflicts, bad_lines, binding_card_reference = set(), {}, {}
    packet_by_ticket = {}
    delivery_counts = Counter()
    for number, binding_card in _packet_lines(text, READING_FIELDS, parse_binding_card, 'malformed_csv', bad_lines):
        record_id = binding_card.binding_card_identity
        original_line, original = binding_card_reference.setdefault(record_id, (number, binding_card))
        if original_line == number:
            packet_by_ticket.setdefault(binding_card.key, []).append(binding_card)
        elif record_id in proof_correction_conflicts or original != binding_card:
            proof_correction_conflicts.add(record_id)
            bad_lines.setdefault(original_line, BindingCardRejection(original_line, binding_card.key, 'conflicting_revision'))
            bad_lines[number] = BindingCardRejection(number, binding_card.key, 'conflicting_revision')
        else:
            delivery_counts[record_id] += 1
    unresolved_keys = {record_id[0] for record_id in proof_correction_conflicts}
    sorted_tickets = [sorted(packet_by_ticket[key], key=lambda item: item.press_revision)
                      for key in sorted(packet_by_ticket) if key not in unresolved_keys]
    verified = tuple(item for packet in sorted_tickets for item in packet)
    return BindingCardIntake(verified, tuple(bad_lines[line] for line in sorted(bad_lines)), delivery_counts.total())


def import_pulltest_slips(text):
    errors = {}
    deliveries = (entry for line, entry in _packet_lines(text, RECEIPT_FIELDS, parse_pulltest_slip, 'malformed_receipts', errors))
    completed = tuple(deliveries)
    return completed, tuple(errors.values())


def load_binding_card_packet(directory: Path):
    source, pulltest_slips = (directory.joinpath(filename).read_text(encoding='utf-8')
                        for filename in ('bind_lot_cards.csv', 'signature_clock_receipts.csv'))
    accepted, binding_card_rejections = import_pulltest_slips(pulltest_slips)
    return import_binding_cards(source), accepted, binding_card_rejections
