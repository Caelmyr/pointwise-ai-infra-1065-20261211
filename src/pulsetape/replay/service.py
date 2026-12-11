"""Enforce consumer card identity and run one qualified page at a time."""
from pulsetape.pages.service import read

from .contracts import check_board, cold, page_error
from .pulses import bind, verify_transition


def check_assignment(state, card, page):
    if state['card_id'] is not None and state['card_id'] != card['card_id']:
        raise ValueError('device is already bound to another card')


def waits_predecessor(state, card, number):
    return card['profile'] == 'continuous' and number > 0 and number-1 not in state['pages']


def check_predecessor(state, card, number):
    """A continuous page after page 0 needs its predecessor applied here."""
    if waits_predecessor(state, card, number):
        raise ValueError(page_error(state, number))


def apply(state, card, raw_page, number):
    check_board(state)
    page = read(card, raw_page, number)
    check_assignment(state, card, number)
    if number in state['pages']:
        raise ValueError('duplicate must use original application receipt')
    check_predecessor(state, card, number)
    next_state, receipt = bind(state, page)
    check_board(next_state)
    return verify_transition(state, next_state, receipt), receipt


def health(state, card=None):
    check_board(state)
    progress = {'device': state['device'], 'initial': state['initial'], 'value': state['parameter'],
                'ticks': state['ticks'], 'applications': state['serial'], 'applied': state['pages'],
                'card_id': state['card_id'], 'profile': state['profile']}
    if card is not None:
        progress['waiting_pages'] = sorted(set(range(len(card['page_ids']))) - set(state['pages']))
        progress['complete'] = not progress['waiting_pages']
        progress['planned_ticks'] = card['ticks']
    return progress


def first_gap(state):
    check_board(state)
    for expected, page in enumerate(state['pages']):
        if page != expected:
            return expected
    return len(state['pages'])


def progress_window(state, first, stop):
    check_board(state)
    if type(first) is not int or type(stop) is not int or not 0 <= first < stop <= 8192:
        raise ValueError('invalid page progress range')
    marked = set(state['pages'])
    return [{'page': page, 'applied': page in marked} for page in range(first, stop)]


def readiness(state, card, raw, number):
    from .contracts import page_error
    from .pulses import remaining_capacity

    check_board(state)
    page = read(card, raw, number)
    same_card = state['card_id'] in (None, card['card_id'])
    duplicate = same_card and number in state['pages']
    waits = same_card and not duplicate and waits_predecessor(state, card, number)
    envelope = remaining_capacity(state['parameter'], page['pulses'])
    if not same_card:
        reason = 'card_mismatch'
    elif duplicate:
        reason = 'receipt_exists'
    elif waits:
        reason = 'missing_predecessor'
    elif not envelope['fits']:
        reason = 'parameter_limit'
    else:
        reason = 'ready'
    return {'device': state['device'], 'page': number, 'ready': reason == 'ready', 'state': reason,
            'profile': card['profile'], 'capacity': envelope, 'blocking_page': number-1 if waits else None,
            'detail': page_error(state, number) if waits else None}


def preview_sequence(state, card, proposed):
    """Forecast the selected page sequence without persisting prospective receipts."""
    check_board(state)
    decisions = []
    for item in proposed:
        number = item['page']
        report = readiness(state, card, item, number)
        if report['ready']:
            page = read(card, item, number)
            state, receipt = bind(state, page)
            report['would_apply'] = {'delta': receipt['delta'], 'value': state['parameter'],
                                     'ticks': receipt['ticks']}
        decisions.append(report)
    return {'decisions': decisions, 'end': health(state, card), 'forecast': True}


def progress(state, card):
    result = health(state, card)
    available = result.get('waiting_pages', [])
    if available and card['profile'] == 'continuous':
        available = available[:1]
    result['eligible_to_inspect'] = available
    result['first_gap'] = first_gap(state)
    return result
