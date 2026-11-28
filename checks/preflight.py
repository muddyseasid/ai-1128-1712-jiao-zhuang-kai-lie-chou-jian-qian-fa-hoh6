def freshness(readings):
    """Glue temperature and binding lot events have distinct entry moments."""
    result = {'within_hour': [], 'late': []}
    for row in readings:
        if row.phase != 'current':
            continue
        lag = (row.received_at - row.observed_at).total_seconds() / 3600
        bucket = 'within_hour' if lag <= 1 else 'late'
        result[bucket].append({'key': row.key, 'lag_hours': round(lag, 3)})
    return result


def bindery_ledger(rows):
    """Cracking tests are destructive, so a held lot is not interchangeable with an untested one."""
    ledger = {}
    for item in rows:
        area = ledger.setdefault(item['area'], {'scheduled': 0, 'held': 0, 'queued': 0, 'units': 0})
        area[item['status']] += 1
        if item['status'] == 'scheduled':
            area['units'] += item['demand']
    return ledger
