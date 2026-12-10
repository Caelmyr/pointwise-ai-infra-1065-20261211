"""Physical signed-16-bit pages and complete card manifest verification."""
import re
import struct

from pulsetape.fixedpoint.contracts import check_pulse, profile
from pulsetape.fragments.contracts import Geometry
from pulsetape.fragments.service import content_id


def valid_digest(value):
    if not isinstance(value, str) or re.fullmatch(r'[0-9a-f]{64}', value) is None:
        raise ValueError('invalid content digest')
    return value


def encode(pulses):
    if not isinstance(pulses, list) or not 1 <= len(pulses) <= 256:
        raise ValueError('invalid pulse page length')
    values = [check_pulse(pulse) for pulse in pulses]
    return struct.pack(f'>{len(values)}h', *values).hex()


def decode(payload, count):
    if not isinstance(payload, str) or len(payload) != count * 4:
        raise ValueError('payload length does not match page geometry')
    try:
        data = bytes.fromhex(payload)
    except ValueError as exc:
        raise ValueError('invalid page encoding') from exc
    if data.hex() != payload:
        raise ValueError('page wire requires canonical lowercase hexadecimal')
    return list(struct.unpack(f'>{count}h', data))


def validate_card(card):
    keys = {'schema','profile','ticks','width','logical_id','page_ids','card_id'}
    if not isinstance(card, dict) or set(card) != keys or type(card['schema']) is not int or card['schema'] != 1:
        raise ValueError('unrecognized card metadata')
    profile(card['profile'])
    geometry = Geometry(card['ticks'], card['width'])
    valid_digest(card['logical_id'])
    if not isinstance(card['page_ids'], list) or len(card['page_ids']) != geometry.page_count:
        raise ValueError('page index does not correspond to card geometry')
    for page in card['page_ids']:
        valid_digest(page)
    if content_id({key: value for key, value in card.items() if key != 'card_id'}) != card['card_id']:
        raise ValueError('card fingerprint mismatch')
    return geometry


def wire_checksum(data):
    from hashlib import sha256

    if not isinstance(data, str):
        raise ValueError('wire data must be a hex string')
    try:
        raw = bytes.fromhex(data)
    except ValueError as exc:
        raise ValueError('wire contains a nonhex character') from exc
    if raw.hex() != data:
        raise ValueError('wire data is not canonical')
    return sha256(raw).hexdigest()
