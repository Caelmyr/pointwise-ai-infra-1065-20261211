"""Published replay evidence can be independently checked by its reader."""
from pulsetape.fixedpoint.contracts import check_pulse, profile
from pulsetape.fragments.contracts import identifier
from pulsetape.fragments.service import content_id
from pulsetape.pages.contracts import valid_digest

KEYS = {'device','card_id','profile','page','page_id','start','ticks','serial','pulses',
        'before','after','delta','min','max','receipt_id'}


def verify_row(receipt):
    if not isinstance(receipt, dict) or receipt.keys() != KEYS:
        raise ValueError('unsupported receipt shape')
    profile(receipt['profile'])
    identifier(receipt['device'], 'device')
    for key in ('card_id','page_id','receipt_id'):
        valid_digest(receipt[key])
    if content_id({key: value for key, value in receipt.items() if key != 'receipt_id'}) != receipt['receipt_id']:
        raise ValueError('receipt fingerprint mismatch')
    fields = ('serial','page','start','ticks','before','after','delta','min','max')
    if any(type(receipt[key]) is not int for key in fields):
        raise ValueError('receipt numerical fields must be integers')
    values = receipt['pulses']
    if not isinstance(values, list) or not 1 <= len(values) <= 256 or len(values) != receipt['ticks']:
        raise ValueError('receipt tick count disagrees')
    value = receipt['before']
    minimum, maximum = value, value
    for pulse in values:
        value += check_pulse(pulse)
        minimum, maximum = min(value, minimum), max(value, maximum)
    if (value, value-receipt['before'], minimum, maximum) != (receipt['after'], receipt['delta'], receipt['min'], receipt['max']):
        raise ValueError('receipt pulse accounting disagrees')
    return receipt
