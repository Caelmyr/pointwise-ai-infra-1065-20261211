"""Data sources and identifiers for the operator entry points."""
import json
from pathlib import Path

from pulsetape.fragments.contracts import identifier

# Default business promise: one integration domain per round, so a fully
# replayed card advances the device by the round's exact residual rounded
# once. Mid-card pages of such a card wait for their predecessors on the
# same device. `seekable` stays available per compile for devices that must
# apply pages independently, accepting per-page rounding drift.
DEFAULT_PROFILE = 'continuous'
LIMIT = 4 * 1024 * 1024


def input_json(path):
    with Path(path).open('rb') as incoming:
        data = incoming.read(LIMIT+1)
    if len(data) > LIMIT:
        raise ValueError('source exceeds read limit')
    try:
        return json.loads(data.decode('utf-8'), object_pairs_hook=unique_fields)
    except (UnicodeError, RecursionError) as exc:
        raise ValueError('source is not supported JSON') from exc


def unique_fields(rows):
    fields = {}
    for key, value in rows:
        if key in fields:
            raise ValueError(f'repeated JSON field {key}')
        fields[key] = value
    return fields


def names(*pairs):
    for label, value in pairs:
        identifier(value, label)
