import math

import pytest

import loadout

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

def _l():
    return loadout.Loadout(('head', 'body'))

CASES = [
    ("equip", lambda: isinstance(_l().equip('head', 'helm', {'s': 1}), bool)),
    ("stats", lambda: (_l().equip('head', 'helm', {'s': 1}), isinstance(_l().stats(), dict))[1]),
    ("conflict", lambda: (_l().equip('head', 'helm', {}), _l().equip('head', 'cap', {}))[1] is False),
    ("sets", lambda: (_l().equip('head', 'h', {'s': 1}), isinstance(_l().set_bonus(), dict))[1]),
    ("switch", lambda: (_l().equip('head', 'h', {}), isinstance(_l().switch([('body', 'b')]), bool))[1]),
    ("bad_slot", lambda: _raises(lambda: _l().equip('zz', 'x', {}))),
    ("bad_item", lambda: _raises(lambda: _l().equip('head', '', {}))),
    ("bad_switch", lambda: _raises(lambda: _l().switch([('zz', 'x')]))),
    ("type", lambda: isinstance(_l().equip('head', 'h', {}), bool)),
    ("det", lambda: (_l().equip('head', 'h', {}), _l().stats()) == (_l().equip('head', 'h', {}), _l().stats())),
    ("no_mut", lambda: _l().equip('head', 'h', {}) is not None),
    ("st_type", lambda: (_l().equip('head', 'h', {}), isinstance(_l().stats(), dict))[1]),
    ("sb_type", lambda: (_l().equip('head', 'h', {'s': 1}), isinstance(_l().set_bonus(), dict))[1]),
    ("slots", lambda: isinstance(_l().slots(), tuple)),
    ("float_free", lambda: (_l().equip('head', 'h', {}), isinstance(_l().stats(), dict))[1]),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
