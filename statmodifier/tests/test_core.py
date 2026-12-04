import math

import pytest

import statmodifier

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

def _s():
    return statmodifier.StatModifier(10.0)

CASES = [
    ("add", lambda: isinstance(_s().add('a', 'add', 2.0), bool)),
    ("value", lambda: (_s().add('a', 'add', 2.0), _s().value() == 12.0)[1]),
    ("mul", lambda: (_s().add('a', 'mul', 2.0), abs(_s().value() - 20.0) < 1e-9)[1]),
    ("order", lambda: (_s().add('a', 'add', 1.0), _s().add('b', 'mul', 2.0), abs(_s().value() - 22.0) < 1e-9)[2]),
    ("remove", lambda: (_s().add('a', 'add', 1.0), _s().remove('a'), _s().value() == 10.0)[2]),
    ("bad_stage", lambda: _raises(lambda: _s().add('a', 'bogus', 1.0))),
    ("bad_value", lambda: _raises(lambda: _s().add('a', 'add', float('nan')))),
    ("bad_name", lambda: _raises(lambda: _s().add('', 'add', 1.0))),
    ("type", lambda: isinstance(_s().add('a', 'add', 1.0), bool)),
    ("det", lambda: (_s().add('a', 'add', 1.0), _s().value()) == (_s().add('a', 'add', 1.0), _s().value())),
    ("no_mut", lambda: _s().add('a', 'add', 1.0) is not None),
    ("val_type", lambda: (_s().add('a', 'add', 1.0), isinstance(_s().value(), float))[1]),
    ("boost", lambda: (_s().add('a', 'mul', 0.5), abs(_s().value() - 5.0) < 1e-9)[1]),
    ("stack", lambda: (_s().add('a', 'add', 1.0), _s().add('b', 'add', 2.0), abs(_s().value() - 13.0) < 1e-9)[2]),
    ("float", lambda: (_s().add('a', 'add', 1.0), isinstance(_s().value(), float))[1]),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
