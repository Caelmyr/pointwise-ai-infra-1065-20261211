"""Freeze training pulses into immutable physical pages and read bounded ranges."""
from pulsetape.fixedpoint.service import describe_numbers
from pulsetape.fragments.contracts import Geometry
from pulsetape.fragments.service import content_id

from .contracts import decode, encode, validate_card, wire_checksum


def seal(traced):
    geometry = Geometry(traced['ticks'], traced['width'])
    if len(traced['pulses']) != geometry.ticks:
        raise ValueError('trace length does not match geometry')
    pages = []
    for page in range(geometry.page_count):
        start, stop = geometry.limits(page)
        fields = {'page': page, 'start': start, 'count': stop-start,
                  'payload': encode(traced['pulses'][start:stop])}
        pages.append({**fields, 'page_id': content_id(fields)})
    manifest = {'schema': 1, 'profile': traced['profile'], 'ticks': geometry.ticks,
                'width': geometry.width, 'logical_id': traced['logical_id'],
                'page_ids': [record['page_id'] for record in pages]}
    card = {**manifest, 'card_id': content_id(manifest)}
    validate_card(card)
    return {'card': card, 'pages': pages}


def read(card, item, requested):
    geometry = validate_card(card)
    start, stop = geometry.limits(requested)
    keys = {'page','start','count','payload','page_id'}
    if not isinstance(item, dict) or set(item) != keys:
        raise ValueError('unrecognized page metadata')
    if (item['page'], item['start'], item['count']) != (requested, start, stop-start):
        raise ValueError('page geometry does not match card')
    body = {key: value for key, value in item.items() if key != 'page_id'}
    if item['page_id'] != card['page_ids'][requested] or item['page_id'] != content_id(body):
        raise ValueError('page fingerprint mismatch')
    pulses = decode(item['payload'], stop-start)
    return {**item, 'pulses': pulses, 'statistics': describe_numbers(pulses),
            'card_id': card['card_id'], 'profile': card['profile'], 'wire_checksum': wire_checksum(item['payload'])}


def page_index(card, first, limit):
    geometry = validate_card(card)
    if type(first) is not int or type(limit) is not int or not 0 <= first < geometry.page_count or not 1 <= limit <= 256:
        raise ValueError('invalid page index range')
    output = []
    for index in range(first, min(first+limit, geometry.page_count)):
        start, stop = geometry.limits(index)
        output.append({'page': index, 'start': start, 'stop': stop, 'id': card['page_ids'][index]})
    return output


def wire_size(card):
    geometry = validate_card(card)
    result = {'pulse_bytes': geometry.ticks*2, 'pages': geometry.page_count,
              'last_page_bytes': 2*(geometry.ticks-(geometry.page_count-1)*geometry.width)}
    return {'card_id': card['card_id'], 'mode': card['profile'], **result}


def compare_indexes(first, second):
    validate_card(first)
    validate_card(second)
    common = min(len(first['page_ids']), len(second['page_ids']))
    changed = [index for index in range(common) if first['page_ids'][index] != second['page_ids'][index]]
    return {'same_card': first['card_id'] == second['card_id'], 'common': common,
            'changed': changed, 'equal': common-len(changed), 'same_source': first['logical_id'] == second['logical_id'],
            'page_counts': [len(first['page_ids']), len(second['page_ids'])]}


def delivery(card, items, start, count):
    """Package only the requested wires for a device in the field."""
    index = page_index(card, start, count)
    if len(index) != len(items):
        raise ValueError('delivery has an incomplete wire range')
    for row, item in zip(index, items, strict=True):
        read(card, item, row['page'])
    body = {'manifest': card, 'start': start, 'stop': index[-1]['page']+1, 'payloads': items}
    return {**body, 'bundle_id': content_id(body)}


def receive(bundle, number):
    required = {'manifest','start','stop','payloads','bundle_id'}
    if not isinstance(bundle, dict) or set(bundle) != required:
        raise ValueError('unrecognized wire delivery')
    body = {key: value for key, value in bundle.items() if key != 'bundle_id'}
    if content_id(body) != bundle['bundle_id']:
        raise ValueError('wire delivery fingerprint mismatch')
    manifest, first, stop = bundle['manifest'], bundle['start'], bundle['stop']
    limit = validate_card(manifest).page_count
    if type(first) is not int or type(stop) is not int or not 0 <= first < stop <= limit:
        raise ValueError('invalid delivery span')
    if not isinstance(bundle['payloads'], list) or len(bundle['payloads']) != stop-first:
        raise ValueError('delivery page count mismatch')
    if type(number) is not int or not first <= number < stop:
        raise ValueError('requested page is absent from wire delivery')
    item = bundle['payloads'][number-first]
    read(manifest, item, number)
    return manifest, item


def window_measurement(bundle):
    card, _ = receive(bundle, bundle['start'])
    hits = []
    first_tick = bundle['start']*card['width']
    for index, item in enumerate(bundle['payloads'], bundle['start']):
        actual = read(card, item, index)
        hits.extend(actual['pulses'])
    return {'start_page': bundle['start'], 'end_page': bundle['stop'], 'profile': card['profile'],
            'start_tick': first_tick, 'stop_tick': first_tick+len(hits), 'pulse_bytes': len(hits)*2,
            'statistics': describe_numbers(hits)}


def check_delivery_range(bundle, expected_card, first, stop):
    if not first < stop:
        raise ValueError('expected delivery range must be nonempty')
    card, _ = receive(bundle, first)
    if card['card_id'] != expected_card or (bundle['start'], bundle['stop']) != (first, stop):
        raise ValueError('wire delivery covers another card or range')
    return [read(card, item, index) for index, item in enumerate(bundle['payloads'], first)]
