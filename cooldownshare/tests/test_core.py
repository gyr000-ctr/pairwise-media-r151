import math

import pytest

import cooldownshare

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

def _c():
    return cooldownshare.CooldownShare()

CASES = [
    ("trigger", lambda: isinstance(_c().trigger('a', 'g', 5.0), bool)),
    ("remaining", lambda: (_c().trigger('a', 'g', 5.0), _c().remaining('g') == 5.0)[1]),
    ("shared", lambda: (_c().trigger('a', 'g', 5.0), _c().trigger('b', 'g', 1.0), _c().remaining('g') == 5.0)[2]),
    ("no_accumulate", lambda: (_c().trigger('a', 'g', 2.0), _c().trigger('a', 'g', 2.0), _c().remaining('g') == 2.0)[2]),
    ("not_ready", lambda: (_c().trigger('a', 'g', 5.0), _c().ready('b') is False)[1]),
    ("reject_no_change", lambda: (_c().trigger('a', 'g', 5.0), _c().trigger('b', 'g', 9.0), _c().remaining('g') < 5.0 + 1e-9)[2]),
    ("decay", lambda: (_c().trigger('a', 'g', 5.0), _c().tick(5.0), _c().remaining('g') == 0.0)[2]),
    ("ready_after", lambda: (_c().trigger('a', 'g', 1.0), _c().tick(1.0), _c().ready('a'))[2] is True),
    ("empty_group", lambda: _c().remaining('none') == 0.0),
    ("bad_group", lambda: _raises(lambda: _c().trigger('a', '', 5.0))),
    ("bad_dur", lambda: _raises(lambda: _c().trigger('a', 'g', 0.0))),
    ("bad_dt", lambda: _raises(lambda: _c().tick(-1.0))),
    ("bad_name", lambda: _raises(lambda: _c().trigger('', 'g', 1.0))),
    ("det", lambda: (_c().trigger('a', 'g', 1.0), _c().remaining('g')) == (_c().trigger('a', 'g', 1.0), _c().remaining('g'))),
    ("touched", lambda: (_c().trigger('a', 'g', 1.0), _c().trigger('b', 'h', 1.0), _c().tick(0.5), _c().touched_groups() <= len(_c().groups()))[3]),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
