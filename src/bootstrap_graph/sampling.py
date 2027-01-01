"""Optional sampling controls shared by configuration and provider requests."""
import math

RANGES = {'temperature': (0, 2), 'top_p': (0, 1)}


def sampling_parameters(config):
    """Keep omission distinct from explicit zero; providers may impose tighter limits."""
    values = {}
    for name, (minimum, maximum) in RANGES.items():
        if name not in config:
            continue
        value = config[name]
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not minimum <= value <= maximum or not math.isfinite(value)):
            raise ValueError(f'{name} must be a finite number between {minimum} and {maximum}')
        values[name] = value
    return values
