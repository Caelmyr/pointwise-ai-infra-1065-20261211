"""Compute deterministic integer pulse streams and exact prefix audits."""
from fractions import Fraction

from .contracts import Phase, check_pulse


def domain_starts(profile, ticks, width):
    """Absolute tick indices where a fresh integration domain begins.

    Domains depend only on the sealed profile and the hardware page
    geometry, never on how the transport fragmented the round.
    """
    if profile == 'seekable':
        return frozenset(range(0, ticks, width))
    return frozenset((0,))


def materialize(rows, starts):
    pulses = []
    phase = Phase()
    for index, (_, value, _) in enumerate(rows):
        if index in starts:
            phase = Phase()
        pulses.append(phase.feed(value))
    return pulses


def describe_numbers(pulses):
    counts = {'positive': 0, 'negative': 0, 'zero': 0}
    for value in pulses:
        check_pulse(value)
        if value > 0:
            counts['positive'] += 1
        elif value < 0:
            counts['negative'] += 1
        else:
            counts['zero'] += 1
    return {'count': len(pulses), 'sum': sum(pulses), 'activity': sum(map(abs, pulses)), **counts}


def evaluate(rows, pulses, split):
    phase = Phase()
    applied = 0
    maximum = Fraction(0)
    failures = []
    domains = []
    start = 0
    for index, (row, pulse) in enumerate(zip(rows, pulses, strict=True)):
        tick, value, _ = row
        if index != 0 and index in split:
            domains.append({'start': start, 'stop': index, **phase.close(), 'actual': applied})
            applied, phase, start = 0, Phase(), index
        phase.feed(value)
        applied += check_pulse(pulse)
        error = abs(phase.exact - applied)
        maximum = max(error, maximum)
        if phase.rounded != applied:
            failures.append({'tick': tick, 'wanted': phase.rounded, 'actual': applied, 'exact': str(phase.exact)})
    domains.append({'start': start, 'stop': len(rows), **phase.close(), 'actual': applied})
    return {'maximum_absolute_error': str(maximum), 'first_failure': failures[0] if failures else None,
            'failure_count': len(failures), 'domains': domains}


def signed_prefix(pulses, start, stop, initial=0):
    report = []
    amount = initial
    for tick, pulse in enumerate(pulses[start:stop], start):
        amount += check_pulse(pulse)
        report.append({'tick': tick, 'pulse': pulse, 'prefix': amount})
    return report


def extreme_points(pulses):
    prefix = signed_prefix(pulses, 0, len(pulses))
    start = {'tick': None, 'pulse': 0, 'prefix': 0}
    low, high = start, start
    for row in prefix:
        if row['prefix'] < low['prefix']:
            low = row
        if row['prefix'] > high['prefix']:
            high = row
    return {'minimum': low, 'maximum': high}
