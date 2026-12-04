import math

import pytest

import talentreset

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

P = [('b', 'a')]


def _t():
    return talentreset.TalentReset(P)

CASES = [
    ("learn", lambda: isinstance(_t().learn('a', 1), bool)),
    ("reset", lambda: (_t().learn('a', 1), isinstance(_t().reset('a'), list))[1]),
    ("refund", lambda: (_t().learn('a', 1), _t().reset('a'), _t().points() == 1)[2]),
    ("cascade", lambda: (_t().learn('a', 1), _t().learn('b', 1), len(_t().reset('a')) >= 1)[2]),
    ("order", lambda: (_t().learn('a', 1), _t().learn('b', 1), isinstance(_t().order(), list))[2]),
    ("bad_node", lambda: _raises(lambda: _t().learn('zz', 1))),
    ("bad_cost", lambda: _raises(lambda: _t().learn('a', 0))),
    ("bad_prereq", lambda: _raises(lambda: talentreset.TalentReset([('x', 'y')]))),
    ("type", lambda: isinstance(_t().learn('a', 1), bool)),
    ("det", lambda: (_t().learn('a', 1), _t().reset('a')) == (_t().learn('a', 1), _t().reset('a'))),
    ("no_mut", lambda: _t().learn('a', 1) is not None),
    ("rs_type", lambda: (_t().learn('a', 1), isinstance(_t().reset('a'), list))[1]),
    ("pt_type", lambda: (_t().learn('a', 1), isinstance(_t().points(), int))[1]),
    ("or_type", lambda: (_t().learn('a', 1), isinstance(_t().order(), list))[1]),
    ("int_points", lambda: (_t().learn('a', 1), isinstance(_t().points(), int))[1]),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
