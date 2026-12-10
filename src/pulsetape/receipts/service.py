"""Read, reconcile, and export the device application history."""
from csv import writer
from io import StringIO

from pulsetape.fragments.service import content_id

from .contracts import verify_row


def reconcile(board, receipts):
    if len(receipts) != board['serial']:
        raise ValueError('receipt cardinality differs from device state')
    parameter, ticks = board['initial'], 0
    seen = set()
    for ordinal, receipt in enumerate(receipts, 1):
        verify_row(receipt)
        if receipt['serial'] != ordinal or receipt['before'] != parameter:
            raise ValueError('receipt chronology disagrees with device state')
        if receipt['device'] != board['device'] or receipt['card_id'] != board['card_id'] or receipt['profile'] != board['profile']:
            raise ValueError('receipt is bound to a different device or card')
        if receipt['page'] in seen:
            raise ValueError('device history repeats a page')
        seen.add(receipt['page'])
        parameter = receipt['after']
        ticks += receipt['ticks']
    if sorted(seen) != board['pages'] or parameter != board['parameter'] or ticks != board['ticks']:
        raise ValueError('receipt totals disagree with stored device state')
    return {'device': board['device'], 'card_id': board['card_id'], 'pages': sorted(seen),
            'applied_ticks': ticks, 'parameter': parameter, 'initial': board['initial'],
            'net_delta': parameter-board['initial'], 'applications': len(receipts)}


def export(board, receipts):
    report = reconcile(board, receipts)
    out = StringIO()
    table = writer(out, lineterminator='\n')
    table.writerow(('serial','page','start','ticks','before','after','delta','receipt_id'))
    for row in receipts:
        table.writerow([row[field] for field in ('serial','page','start','ticks','before','after','delta','receipt_id')])
    return {**report, 'history_id': content_id([row['receipt_id'] for row in receipts]), 'csv': out.getvalue()}


def audit_ticks(board, receipts, from_tick, until):
    report = reconcile(board, receipts)
    if type(from_tick) is not int or type(until) is not int or not 0 <= from_tick < until <= 8192:
        raise ValueError('invalid receipt tick range')
    projected = []
    for row in receipts:
        for tick, pulse in enumerate(row['pulses'], row['start']):
            if from_tick <= tick < until:
                projected.append({'tick': tick, 'pulse': pulse, 'page': row['page'], 'receipt_id': row['receipt_id']})
    projected.sort(key=lambda tick: tick['tick'])
    return {'card_id': report['card_id'], 'start': from_tick, 'stop': until, 'rows': projected,
            'applied': len(projected), 'delta': sum(tick['pulse'] for tick in projected)}


def find_receipt(receipts, index):
    if type(index) is not int or index < 0:
        raise ValueError('invalid page index')
    for row in receipts:
        if row['page'] == index:
            return verify_row(row)
    raise ValueError('device has no receipt for this page')


def check_card_history(card, board, receipts):
    from pulsetape.pages.contracts import validate_card

    geometry = validate_card(card)
    report = reconcile(board, receipts)
    if receipts and (report['card_id'] != card['card_id'] or board['profile'] != card['profile']):
        raise ValueError('device history has another card fingerprint')
    earlier = set()
    missing_predecessors = []
    applied_bytes = 0
    for row in receipts:
        page = row['page']
        start, stop = geometry.limits(page)
        if (row['start'], row['ticks'], row['page_id']) != (start, stop-start, card['page_ids'][page]):
            raise ValueError('receipt does not describe this card page')
        if card['profile'] == 'continuous' and page > 0 and page-1 not in earlier:
            missing_predecessors.append({'page': page, 'serial': row['serial'], 'missing': page-1})
        earlier.add(page)
        applied_bytes += 2*row['ticks']
    pending = sorted(set(range(geometry.page_count)) - earlier)
    return {**report, 'profile': card['profile'], 'pending_pages': pending, 'applied_payload_bytes': applied_bytes,
            'out_of_order': missing_predecessors, 'all_pages_applied': not pending}


def parameter_trace(board, receipts, first, stop):
    report = reconcile(board, receipts)
    if type(first) is not int or type(stop) is not int or not 0 <= first < stop <= report['applications']:
        raise ValueError('invalid application index range')
    readings = []
    for receipt in receipts[first:stop]:
        current = receipt['before']
        for tick, value in enumerate(receipt['pulses'], receipt['start']):
            current += value
            readings.append({'serial': receipt['serial'], 'page': receipt['page'], 'tick': tick,
                             'pulse': value, 'parameter': current})
    return {'device': report['device'], 'card_id': report['card_id'], 'first_application': first,
            'end_application': stop, 'first_value': receipts[first]['before'], 'trace': readings}


def compare_devices(left, left_rows, right, right_rows):
    a, b = reconcile(left,left_rows), reconcile(right,right_rows)
    seen_left, seen_right = set(a['pages']), set(b['pages'])
    comparable = a['card_id'] == b['card_id'] and a['card_id'] is not None
    return {'left': a, 'right': b, 'same_card': comparable, 'common': sorted(seen_left & seen_right) if comparable else [],
            'delta_difference': a['net_delta']-b['net_delta'], 'tick_difference': a['applied_ticks']-b['applied_ticks'],
            'left_only': sorted(seen_left-seen_right) if comparable else None,
            'right_only': sorted(seen_right-seen_left) if comparable else None}


def receipt_activity(board, receipts):
    report = reconcile(board, receipts)
    read_ticks = report['applied_ticks']
    stats = {'positive': 0, 'negative': 0, 'idle': 0}
    fragments = []
    for row in receipts:
        last = row['start']+row['ticks']
        fragments.append({'page': row['page'], 'start': row['start'], 'stop': last, 'delta': row['delta']})
        for pulse in row['pulses']:
            if pulse > 0:
                stats['positive'] += 1
            elif pulse < 0:
                stats['negative'] += 1
            else:
                stats['idle'] += 1
    return {'device': report['device'], 'read_ticks': read_ticks, 'activity': stats, 'intervals': fragments,
            'idle_ratio': f"{stats['idle']}/{read_ticks}" if read_ticks else None}
