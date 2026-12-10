"""Compile and inspect tape proposals before freezing physical pages."""
from fractions import Fraction

from pulsetape.fragments.service import logical_id, ordered

from .contracts import profile as valid_profile
from .reduce import describe_numbers, evaluate, materialize, transport_windows


def trace(record, profile):
    valid_profile(profile)
    rows = ordered(record)
    windows = transport_windows(rows)
    pulses = materialize(windows)
    return {'profile': profile, 'logical_id': logical_id(record, rows), 'pulses': pulses,
            'ticks': record['ticks'], 'width': record['width'], 'stats': describe_numbers(pulses)}


def trace_audit(record, profile, pulses):
    valid_profile(profile)
    rows = ordered(record)
    if not isinstance(pulses, list) or len(pulses) != len(rows):
        raise ValueError('pulse count does not match logical ticks')
    boundaries = range(0, len(rows), record['width']) if profile == 'seekable' else (0,)
    result = evaluate(rows, pulses, boundaries)
    exact = sum((Fraction(value) for _, value, _ in rows), Fraction(0))
    return {'logical_id': logical_id(record, rows), 'profile': profile, 'total_residual': str(exact),
            'global_rounding_target': round(exact), 'pulse_statistics': describe_numbers(pulses), **result}


def compare(first, second):
    a, b = first['pulses'], second['pulses']
    overlap = min(len(a), len(b))
    differences = [tick for tick in range(overlap) if a[tick] != b[tick]]
    first_extra = list(range(overlap, len(a)))
    second_extra = list(range(overlap, len(b)))
    cumulative = 0
    max_distance = 0
    for left, right in zip(a, b):
        cumulative += left-right
        max_distance = max(max_distance, abs(cumulative))
    return {'same_input': first['logical_id'] == second['logical_id'], 'different_ticks': differences,
            'first_only': first_extra, 'second_only': second_extra, 'max_prefix_difference': max_distance,
            'sum_difference': sum(a)-sum(b)}


def report_window(traced, start, stop):
    from .reduce import extreme_points, signed_prefix

    pulses = traced['pulses']
    if type(start) is not int or type(stop) is not int or not 0 <= start < stop <= len(pulses):
        raise ValueError('invalid pulse trace window')
    initial = sum(pulses[:start])
    return {'logical_id': traced['logical_id'], 'profile': traced['profile'], 'start': start, 'stop': stop,
            'initial_prefix': initial, 'rows': signed_prefix(pulses, start, stop, initial),
            'local_extrema': extreme_points(pulses[start:stop])}


def explain_domains(record, traced):
    audit = trace_audit(record, traced['profile'], traced['pulses'])
    exact = Fraction(audit['total_residual'])
    local_target = sum(domain['pulse_total'] for domain in audit['domains'])
    actual = audit['pulse_statistics']['sum']
    return {'scope': traced['profile'], 'logical_id': traced['logical_id'],
            'domain_sizes': [row['ticks'] for row in audit['domains']],
            'global_residual': str(exact), 'global_target': round(exact),
            'scoped_target': local_target, 'actual_total': actual,
            'contract_gap': round(exact)-local_target, 'unexplained_gap': local_target-actual,
            'prefix_failures': audit['failure_count']}
