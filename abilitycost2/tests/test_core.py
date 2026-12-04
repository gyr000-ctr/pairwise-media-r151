import math

import pytest

import abilitycost2

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

def _a():
    return abilitycost2.AbilityCost2(100.0, 1.0)

CASES = [
    ("cast", lambda: isinstance(_a().cast('fire', 20.0), bool)),
    ("pool", lambda: (_a().cast('fire', 20.0), _a().pool() == 80.0)[1]),
    ("insufficient", lambda: (_a().cast('fire', 500.0) is False)),
    ("regen", lambda: (_a().cast('fire', 20.0), _a().tick(10.0), _a().pool() > 80.0)[2]),
    ("cap", lambda: (_a().tick(1000.0), _a().pool() <= 100.0 + 1e-12)[1]),
    ("bad_pool", lambda: _raises(lambda: abilitycost2.AbilityCost2(0.0, 1.0))),
    ("bad_regen", lambda: _raises(lambda: abilitycost2.AbilityCost2(100.0, -1.0))),
    ("bad_cost", lambda: _raises(lambda: _a().cast('fire', -1.0))),
    ("type", lambda: isinstance(_a().cast('fire', 1.0), bool)),
    ("det", lambda: (_a().cast('fire', 5.0), _a().pool()) == (_a().cast('fire', 5.0), _a().pool())),
    ("no_mut", lambda: _a().cast('fire', 1.0) is not None),
    ("pl_type", lambda: (_a().cast('fire', 1.0), isinstance(_a().pool(), float))[1]),
    ("rg_type", lambda: (_a().tick(0.5), isinstance(_a().pool(), float))[1]),
    ("cap_type", lambda: (_a().tick(0.5), isinstance(_a().pool(), float))[1]),
    ("float", lambda: (_a().cast('fire', 2.0), isinstance(_a().pool(), float))[1]),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
