"""Resolve transport envelopes to absolute training positions."""
from collections import Counter
from hashlib import sha256
import json

from .contracts import Fragment, Geometry, MAX_FRAGMENTS, identifier


def canonical(document):
    return json.dumps(document, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def content_id(document):
    return sha256(canonical(document).encode('ascii')).hexdigest()


def source(name, ticks, width, rows):
    identifier(name, 'capture')
    layout = Geometry(ticks, width)
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_FRAGMENTS:
        raise ValueError('capture needs a bounded nonempty fragment list')
    records = {}
    for row in rows:
        parsed = Fragment.parse(row, ticks)
        prior = records.setdefault(parsed.id, parsed)
        if prior != parsed:
            raise ValueError(f'conflicting replay of transport fragment {parsed.id}')
    frames = sorted(records.values(), key=lambda frame: (frame.start, frame.id))
    return {'capture': name, 'ticks': layout.ticks, 'width': layout.width,
            'fragments': [frame.document() for frame in frames]}


def lanes(record):
    observations = {}
    owners = {}
    overlaps = Counter()
    padding = 0
    for frame in record['fragments']:
        for index, value in enumerate(frame['values'], frame['start']):
            if value is None:
                padding += 1
                continue
            if index in observations:
                if observations[index] != value:
                    raise ValueError(f'conflicting residuals at tick {index}')
                overlaps[index] += 1
            else:
                observations[index] = value
                owners[index] = frame['id']
    return observations, owners, overlaps, padding


def coverage(record):
    observed, _, overlaps, padding = lanes(record)
    missing = [tick for tick in range(record['ticks']) if tick not in observed]
    return {'capture': record['capture'], 'expected': record['ticks'], 'observed': len(observed),
            'missing': missing, 'dedup_hits': sum(overlaps.values()), 'padding': padding,
            'transport_fragments': len(record['fragments'])}


def ordered(record):
    values, owners, _, _ = lanes(record)
    missing = [tick for tick in range(record['ticks']) if tick not in values]
    if missing:
        raise ValueError(f'capture is missing tick {missing[0]}')
    return [(tick, values[tick], owners[tick]) for tick in range(record['ticks'])]


def logical_id(record, rows):
    return content_id({'ticks': record['ticks'], 'width': record['width'],
                       'values': [value for _, value, _ in rows]})


def audit_range(record, start, stop):
    if type(start) is not int or type(stop) is not int or not 0 <= start < stop <= record['ticks']:
        raise ValueError('invalid capture tick range')
    values, owners, overlaps, _ = lanes(record)
    rows = [{'tick': tick, 'residual': values.get(tick), 'source': owners.get(tick),
             'duplicates': overlaps[tick]} for tick in range(start, stop)]
    return {'start': start, 'stop': stop, 'rows': rows, 'valid_ticks': sum(row['source'] is not None for row in rows)}


def contrast(first, second):
    before, _, _, _ = lanes(first)
    after, _, _, _ = lanes(second)
    changed = [tick for tick in sorted(before.keys() & after.keys()) if before[tick] != after[tick]]
    return {'same_shape': (first['ticks'], first['width']) == (second['ticks'], second['width']),
            'residual_changes': changed, 'first_only': sorted(before.keys()-after.keys()),
            'second_only': sorted(after.keys()-before.keys())}


def support_spans(record):
    """Summarize contiguous evidence, preserving missing and padded positions."""
    values, owners, overlaps, _ = lanes(record)
    spans = []
    for index in range(record['ticks']):
        present = index in values
        if not spans or spans[-1]['present'] != present:
            spans.append({'start': index, 'stop': index, 'present': present,
                          'contributors': set(), 'retries': 0})
        segment = spans[-1]
        segment['stop'] = index+1
        if present:
            segment['contributors'].add(owners[index])
            segment['retries'] += overlaps[index]
    for segment in spans:
        segment['contributors'] = sorted(segment['contributors'])
    return spans


def transport_inventory(record):
    _, owners, _, _ = lanes(record)
    contributed = Counter(owners.values())
    result = []
    for fragment in record['fragments']:
        slots = [index for index, value in enumerate(fragment['values'], fragment['start']) if value is not None]
        result.append({'source': fragment['id'], 'start': fragment['start'], 'slots': len(fragment['values']),
                       'supported': slots, 'owned': contributed[fragment['id']],
                       'retry_slots': len(slots)-contributed[fragment['id']]})
    return {'capture': record['capture'], 'fragments': result, 'spans': support_spans(record)}
