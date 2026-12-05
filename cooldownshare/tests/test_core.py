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
    ("remaining", lambda: (lambda c: (c.trigger('a', 'g', 5.0), c.remaining('g') == 5.0)[1])(_c())),
    ("shared", lambda: (lambda c: (c.trigger('a', 'g', 5.0), c.trigger('b', 'g', 1.0), c.remaining('g') == 5.0)[2])(_c())),
    ("no_accumulate", lambda: (lambda c: (c.trigger('a', 'g', 2.0), c.trigger('a', 'g', 2.0), c.remaining('g') == 2.0)[2])(_c())),
    ("not_ready", lambda: (lambda c: (c.trigger('a', 'g', 5.0), c.ready('b') is False)[1])(_c())),
    ("reject_no_change", lambda: (lambda c: (c.trigger('a', 'g', 5.0), c.trigger('b', 'g', 9.0), c.remaining('g') < 5.0 + 1e-9)[2])(_c())),
    ("decay", lambda: (lambda c: (c.trigger('a', 'g', 5.0), c.tick(5.0), c.remaining('g') == 0.0)[2])(_c())),
    ("ready_after", lambda: (lambda c: (c.trigger('a', 'g', 1.0), c.tick(1.0), c.ready('a'))[2] is True)(_c())),
    ("empty_group", lambda: _c().remaining('none') == 0.0),
    ("bad_group", lambda: _raises(lambda: _c().trigger('a', '', 5.0))),
    ("bad_dur", lambda: _raises(lambda: _c().trigger('a', 'g', 0.0))),
    ("bad_dt", lambda: _raises(lambda: _c().tick(-1.0))),
    ("bad_name", lambda: _raises(lambda: _c().trigger('', 'g', 1.0))),
    ("det", lambda: (lambda x, y: (x.trigger('a', 'g', 1.0), x.remaining('g')) == (y.trigger('a', 'g', 1.0), y.remaining('g')))(_c(), _c())),
    ("touched", lambda: (lambda c: (c.trigger('a', 'g', 1.0), c.trigger('b', 'h', 1.0), c.tick(0.5), c.touched_groups() <= len(c.groups()))[3])(_c())),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
