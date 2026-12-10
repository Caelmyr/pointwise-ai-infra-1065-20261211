"""Execute a proposed page on the device and prepare the persistent record."""
from pulsetape.fragments.contracts import bounded
from pulsetape.fragments.service import content_id

from .contracts import MAXIMUM, MINIMUM


def advance(parameter, pulses):
    before = parameter
    extrema = [before, before]
    for pulse in pulses:
        parameter = bounded(parameter + pulse, MINIMUM, MAXIMUM, 'updated device parameter')
        extrema[0] = min(extrema[0], parameter)
        extrema[1] = max(extrema[1], parameter)
    return {'before': before, 'after': parameter, 'delta': parameter-before, 'min': extrema[0], 'max': extrema[1]}


def bind(state, page):
    update = advance(state['parameter'], page['pulses'])
    fields = {'device': state['device'], 'card_id': page['card_id'], 'profile': page['profile'],
              'page': page['page'], 'page_id': page['page_id'], 'start': page['start'], 'ticks': page['count'],
              'serial': state['serial']+1, 'pulses': page['pulses'][:], **update}
    receipt = {**fields, 'receipt_id': content_id(fields)}
    state = {**state, 'parameter': fields['after'], 'card_id': fields['card_id'], 'profile': fields['profile'],
             'pages': sorted([*state['pages'], page['page']]), 'ticks': state['ticks']+fields['ticks'],
             'serial': fields['serial']}
    return state, receipt


def remaining_capacity(parameter, pulses):
    low, high = MINIMUM, MAXIMUM
    displacement = 0
    for pulse in pulses:
        displacement += pulse
        low = max(low, MINIMUM-displacement)
        high = min(high, MAXIMUM-displacement)
    return {'min_start': low, 'max_start': high, 'current': parameter,
            'fits': low <= parameter <= high, 'whole_page_delta': displacement}


def verify_transition(before, after, evidence):
    if evidence['before'] != before['parameter'] or evidence['after'] != after['parameter']:
        raise ValueError('device transition parameter mismatch')
    if before['serial']+1 != after['serial'] or evidence['serial'] != after['serial']:
        raise ValueError('device transition serial mismatch')
    if after['ticks']-before['ticks'] != evidence['ticks']:
        raise ValueError('device transition tick mismatch')
    prior_pages, current_pages = set(before['pages']), set(after['pages'])
    if not prior_pages <= current_pages or current_pages-prior_pages != {evidence['page']}:
        raise ValueError('device transition page mismatch')
    if (after['card_id'], after['profile']) != (evidence['card_id'], evidence['profile']):
        raise ValueError('device transition card mismatch')
    return after
