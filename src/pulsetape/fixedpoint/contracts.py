"""Fixed-point replay choices and bounds."""
from dataclasses import dataclass
from fractions import Fraction

PROFILES = ('continuous', 'seekable')
PULSE_MIN, PULSE_MAX = -32768, 32767


def profile(value):
    if value not in PROFILES:
        raise ValueError('profile must be continuous or seekable')
    return value


def check_pulse(value):
    if type(value) is not int or not PULSE_MIN <= value <= PULSE_MAX:
        raise ValueError('pulse is outside signed 16-bit range')
    return value


@dataclass
class Phase:
    exact: Fraction = Fraction(0)
    rounded: int = 0
    length: int = 0

    def feed(self, residual):
        self.exact += Fraction(residual)
        next_total = round(self.exact)
        step = check_pulse(next_total-self.rounded)
        self.rounded = next_total
        self.length += 1
        return step

    def close(self):
        return {'exact': str(self.exact), 'pulse_total': self.rounded, 'ticks': self.length,
                'error': str(Fraction(self.rounded)-self.exact)}
