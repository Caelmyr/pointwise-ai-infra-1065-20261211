"""Input contracts for logical training ticks and transport fragments."""
from dataclasses import dataclass
from fractions import Fraction
import re

MAX_TICKS = 8192
MAX_FRAGMENTS = 2048


def identifier(value, name='identifier'):
    if not isinstance(value, str) or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,39}', value) is None:
        raise ValueError(f'invalid {name}')
    return value


def bounded(value, minimum, maximum, label):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f'{label} must be an integer between {minimum} and {maximum}')
    return value


def residual(value):
    if type(value) is not int and (not isinstance(value, str) or re.fullmatch(r'[+-]?\d{1,8}(?:/\d{1,7}|\.\d{1,7})?', value) is None):
        raise ValueError('residual must be an integer or a rational string')
    try:
        result = Fraction(value)
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError('invalid residual') from exc
    if abs(result) > 4096 or result.denominator > 1000000:
        raise ValueError('residual exceeds the supported range or precision')
    return result


@dataclass(frozen=True)
class Geometry:
    ticks: int
    width: int

    def __post_init__(self):
        bounded(self.ticks, 1, MAX_TICKS, 'ticks')
        bounded(self.width, 1, min(self.ticks, 256), 'page width')

    @property
    def page_count(self):
        return (self.ticks + self.width - 1) // self.width

    def limits(self, page):
        bounded(page, 0, self.page_count - 1, 'page')
        start = page * self.width
        return start, min(start + self.width, self.ticks)


@dataclass(frozen=True)
class Fragment:
    id: str
    start: int
    values: tuple

    @classmethod
    def parse(cls, row, ticks):
        if not isinstance(row, dict) or set(row) != {'id', 'start', 'values'}:
            raise ValueError('fragment requires id, start and values')
        name = identifier(row['id'], 'fragment')
        start = bounded(row['start'], 0, ticks-1, 'fragment start')
        source = row['values']
        if not isinstance(source, list) or not 1 <= len(source) <= 512:
            raise ValueError('fragment values must be a bounded nonempty array')
        values = tuple(None if value is None else str(residual(value)) for value in source)
        if any(value is not None and start + offset >= ticks for offset, value in enumerate(values)):
            raise ValueError('nonpadding value lies outside the training schedule')
        return cls(name, start, values)

    def document(self):
        return {'id': self.id, 'start': self.start, 'values': list(self.values)}
