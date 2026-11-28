import json
from datetime import datetime, timezone

from .contracts import PublishError, ImprintBookEntry, StalePlan
from .export import canonical, digest
from .storage import ImprintBook, version

HEAD = 'version, document, issued_at, operator, budget, item_count'


def active_binding_cards(imprint_book: ImprintBook):
    with imprint_book.connection() as database:
        return version(database)


def imprint_book_history(imprint_book: ImprintBook, limit=30, before=None):
    if not 1 <= limit <= 100 or (before is not None and before < 1):
        raise PublishError('invalid_history_window')
    with imprint_book.connection() as database:
        if before is None:
            rows = database.execute(f'SELECT {HEAD} FROM releases ORDER BY version DESC LIMIT ?', (limit,)).fetchall()
        else:
            rows = database.execute(f'SELECT {HEAD} FROM releases WHERE version < ? ORDER BY version DESC LIMIT ?',
                                    (before, limit)).fetchall()
    return [ImprintBookEntry(**dict(record)).present() for record in rows]


def read_imprint_book(imprint_book: ImprintBook, requested):
    with imprint_book.connection() as database:
        row = database.execute(f'SELECT {HEAD}, body FROM releases WHERE version = ?', (requested,)).fetchone()
    if row is None:
        return None
    metadata = dict(row)
    document = json.loads(metadata.pop('body'))
    if digest(document) != metadata['document']:
        raise PublishError('receipt_checksum_disagreement')
    return {'release': ImprintBookEntry(**metadata).present(), 'plan': document}


def sign_sampling_sheet(imprint_book: ImprintBook, sampling_sheet, claimed_digest, expected_version, operator):
    operator = operator.strip()
    if not operator or len(operator) > 40 or not operator.isprintable():
        raise PublishError('invalid_operator')
    fingerprint = digest(sampling_sheet)
    if claimed_digest != fingerprint:
        raise StalePlan('plan_changed')
    scheduled = sum(row['status'] == 'scheduled' for row in sampling_sheet['rows'])
    if scheduled == 0:
        raise PublishError('nothing_to_publish')
    body = canonical(sampling_sheet)
    with imprint_book.transaction() as database:
        existing = database.execute(f'SELECT {HEAD} FROM releases WHERE document = ?', (fingerprint,)).fetchone()
        if existing:
            return ImprintBookEntry(**dict(existing), replay=True).present()
        latest = version(database)
        if latest != expected_version:
            raise StalePlan('register_changed')
        imprint_book_entry = ImprintBookEntry(latest + 1, fingerprint, datetime.now(timezone.utc).isoformat(), operator, sampling_sheet['budget'], scheduled)
        prior = database.execute('SELECT document FROM releases WHERE version = ?', (latest,)).fetchone()
        previous_hash = prior['document'] if prior else None
        database.execute(f'INSERT INTO releases ({HEAD}, body, previous_document) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                         (imprint_book_entry.version, fingerprint, imprint_book_entry.issued_at, operator, sampling_sheet['budget'],
                          scheduled, body, previous_hash))
    return imprint_book_entry.present()


def compare_imprint_book_entries(imprint_book, left_version, right_version):
    from .export import compare_plans
    left, right = read_imprint_book(imprint_book, left_version), read_imprint_book(imprint_book, right_version)
    if left is None or right is None:
        return None
    return {'from': left['release'], 'to': right['release'], 'changed': compare_plans(left['plan'], right['plan'])}


def summarize_imprint_book(imprint_book, version_number):
    from .export import imprint_book_signed_summary
    data = read_imprint_book(imprint_book, version_number)
    return None if data is None else imprint_book_signed_summary(data['release'], data['plan'])
