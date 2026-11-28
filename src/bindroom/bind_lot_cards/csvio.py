import csv
from datetime import datetime, timezone
from math import isfinite
from unicodedata import normalize

from .contracts import BindingCard, PulltestSlip
from ..settings import SIGNALS, COHORTS, CLASSIFIER

FIELDS = tuple(field[0] for field in SIGNALS)
BASE_FIELDS = (
    'key', 'revision', 'area', 'cohort', 'observed_at', 'received_at', 'due_at',
    'demand', 'impact', 'locked', 'clearance', 'phase',
)
READING_FIELDS = (*BASE_FIELDS, *FIELDS)
RECEIPT_FIELDS = ('key', 'revision', 'confirmed_at', 'received_at', 'value')


NATIVE_READING_COLUMNS = ('binding_batch', 'press_revision', 'print_cell', 'binding_class', 'logged_at', 'proof_received', 'press_closes', 'destructive_copies', 'print_priority', 'proof_sealed', 'binder_signed', 'press_session') + FIELDS
NATIVE_RECEIPT_COLUMNS = ('binding_batch', 'press_revision', 'pulled_at', 'signed_test_read', 'adhesive_failure')


def instant(text: str) -> datetime:
    value = datetime.fromisoformat(text.strip())
    if value.utcoffset() is None:
        raise ValueError('timezone_required')
    return value.astimezone(timezone.utc)


def unsigned(text: str, low: int, high: int, label: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise ValueError(label) from exc
    if not low <= value <= high:
        raise ValueError(label)
    return value


def flag(token: str) -> bool:
    value = token.strip().lower()
    if value not in {'yes', 'no'}:
        raise ValueError('invalid_flag')
    return value == 'yes'


def number(raw: str) -> float:
    value = float(normalize('NFKC', raw.strip()))
    if not isfinite(value):
        raise ValueError('nonfinite_measurement')
    return value


def _reading_cells(row):
    mapped = {}
    for input_name, native_name in zip(READING_FIELDS, NATIVE_READING_COLUMNS, strict=True):
        mapped[native_name] = row[input_name]
    return mapped


def _result_cells(row):
    return {
        'binding_batch': row['key'],
        'press_revision': row['revision'],
        'pulled_at': row['confirmed_at'],
        'signed_test_read': row['received_at'],
        'adhesive_failure': row['value'],
    }


def _signal(token, label, low, high):
    text = token.strip()
    if text in ('', 'NA', 'NULL'):
        return None
    measured = number(text)
    if low <= measured <= high:
        return measured
    raise ValueError(f'outside_range:{label}')


def parse_binding_card(row: dict[str, str]) -> BindingCard:
    cells = row if 'binding_batch' in row else _reading_cells(row)
    key, print_cell = cells['binding_batch'].strip(), cells['print_cell'].strip()
    if not key or not print_cell or len(key) > 48 or any(c in key for c in '\r\n\t'):
        raise ValueError('invalid_ticket_key')
    press_session = cells['press_session']
    if press_session not in {'history', 'current'}:
        raise ValueError('invalid_phase')
    binding_card_observed, binding_card_received, due = (instant(cells[name]) for name in ('logged_at', 'proof_received', 'press_closes'))
    if binding_card_received < binding_card_observed or due <= binding_card_observed:
        raise ValueError('invalid_date_order')
    glue_c = _signal(row['glue_c'], 'glue_c', 135.0, 184.0)
    spine_mm = _signal(row['spine_mm'], 'spine_mm', 3.0, 34.0)
    stock_gsm = _signal(row['stock_gsm'], 'stock_gsm', 54.0, 190.0)
    binding_class = cells['binding_class'].strip()
    if not binding_class:
        raise ValueError('missing_cohort')
    if press_session == 'history' and binding_class not in COHORTS:
        raise ValueError('unknown_training_cohort')
    return BindingCard(
        key=key, press_revision=unsigned(cells['press_revision'], 1, 999, 'invalid_revision'),
        print_cell=print_cell, binding_class=binding_class, logged_at=binding_card_observed, proof_received=binding_card_received, press_closes=due,
        values=(glue_c, spine_mm, stock_gsm), destructive_copies=unsigned(cells['destructive_copies'], 1, 24, 'invalid_demand'),
        print_priority=unsigned(cells['print_priority'], 1, 9, 'invalid_impact'), proof_sealed=flag(cells['proof_sealed']),
        binder_signed=flag(cells['binder_signed']), press_session=press_session,
    )


def parse_pulltest_slip(row: dict[str, str]) -> PulltestSlip:
    cells = row if 'binding_batch' in row else _result_cells(row)
    key = cells['binding_batch'].strip()
    confirmed, binding_card_received = (instant(cells[field]) for field in ('pulled_at', 'signed_test_read'))
    value = number(cells['adhesive_failure'])
    if not key or binding_card_received < confirmed or value < 0 or (CLASSIFIER and value not in (0, 1)):
        raise ValueError('invalid_receipt')
    return PulltestSlip(key, unsigned(cells['press_revision'], 1, 999, 'invalid_revision'), confirmed, binding_card_received, value)


def binding_card_csv_stream(lines, binding_card_columns):
    reader = csv.DictReader(lines, strict=True)
    if not reader.fieldnames:
        raise ValueError('empty_file')
    reader.fieldnames[0] = reader.fieldnames[0].lstrip('\ufeff')
    fields = reader.fieldnames
    if len(fields) != len(set(fields)):
        raise ValueError('invalid_header')
    native = NATIVE_READING_COLUMNS if binding_card_columns == READING_FIELDS else NATIVE_RECEIPT_COLUMNS
    if set(fields) not in (set(native), set(binding_card_columns)):
        raise ValueError('invalid_header')
    return reader


def binding_card_layout_matches(row):
    return None not in row and all(value is not None for value in row.values())


def inbound_key(row):
    return row.get('binding_batch') or row.get('key') or ''
