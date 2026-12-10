"""Device state and the bounds of its signed hardware parameter."""
from pulsetape.fragments.contracts import bounded, identifier

MINIMUM = -(2**31)
MAXIMUM = 2**31-1


def cold(name, initial=0):
    identifier(name, 'device')
    bounded(initial, MINIMUM, MAXIMUM, 'device parameter')
    return {'device': name, 'initial': initial, 'parameter': initial, 'card_id': None,
            'profile': None, 'pages': [], 'ticks': 0, 'serial': 0}


def check_board(state):
    identifier(state['device'], 'device')
    bounded(state['initial'], MINIMUM, MAXIMUM, 'initial parameter')
    bounded(state['parameter'], MINIMUM, MAXIMUM, 'device parameter')
    marks = state['pages']
    if state['serial'] != len(marks) or marks != sorted(set(marks)) or state['ticks'] < len(marks):
        raise ValueError('device bookkeeping is inconsistent')
    if (bool(marks) != (state['card_id'] is not None)) or (bool(marks) != (state['profile'] is not None)):
        raise ValueError('device card binding is inconsistent')


def page_error(state, page):
    return f"device {state['device']} awaits predecessor page {page-1}"
