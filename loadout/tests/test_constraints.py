"""约束可测性测试：槽位校验、冲突拒绝、原子切换、逐档套装加成、性能。"""

import time

import pytest

import loadout
from loadout import InvalidItemError, InvalidSlotError


def make(slots=("head", "body", "hands", "feet"), thresholds=None):
    return loadout.Loadout(slots, set_thresholds=thresholds)


# ---- 非法槽位与非法装备可区分报错 ----

def test_bad_slot_raises_invalid_slot():
    lo = make()
    with pytest.raises(InvalidSlotError):
        lo.equip("zz", "helm", {})


def test_bad_item_raises_invalid_item():
    lo = make()
    with pytest.raises(InvalidItemError):
        lo.equip("head", "", {})


def test_errors_are_distinguishable_and_value_error():
    lo = make()
    with pytest.raises(InvalidSlotError):
        lo.equip("zz", "", {})  # 槽位先校验 → 槽位错误而非装备错误
    with pytest.raises(InvalidItemError):
        lo.equip("head", "", {})
    # 两者都可按 ValueError 捕获
    with pytest.raises(ValueError):
        lo.equip("zz", "x", {})
    with pytest.raises(ValueError):
        lo.equip("head", "", {})
    assert not issubclass(InvalidItemError, InvalidSlotError)
    assert not issubclass(InvalidSlotError, InvalidItemError)


# ---- 同槽位冲突必须拒绝并指出冲突 ----

def test_slot_conflict_rejected_and_reported():
    lo = make()
    assert lo.equip("head", "helm", {"s": 1}) is True
    assert lo.equip("head", "cap", {"t": 1}) is False
    # 指出冲突：槽位、当前装备、尝试装备
    assert lo.last_conflict == ("head", "helm", "cap")
    # 状态未被修改
    assert lo.equipped() == {"head": "helm"}
    assert lo.stats() == {"s": 1}


def test_same_item_reequip_is_idempotent():
    lo = make()
    assert lo.equip("head", "helm", {"s": 1}) is True
    assert lo.equip("head", "helm", {"s": 1}) is True
    assert lo.stats() == {"s": 1}


# ---- 套装加成与逐件累加一致（≤1e-9），阈值逐档生效 ----

def test_set_bonus_consistent_with_stats():
    lo = make()
    lo.equip("head", "h", {"s": 1, "x": 0.5})
    lo.equip("body", "b", {"s": 1, "x": 0.25})
    lo.equip("hands", "g", {"s": 1})
    lo.equip("feet", "f", {"x": 0.125})
    stats = lo.stats()
    bonus = lo.set_bonus()
    assert set(stats) == set(bonus)
    for name, total in stats.items():
        assert abs(bonus[name]["count"] - total) <= 1e-9


def test_set_thresholds_tier_by_tier():
    lo = make(thresholds={"s": (2, 4)})
    lo.equip("head", "h", {"s": 1})
    assert lo.set_bonus()["s"]["tiers"] == 0   # 1 件：未达任何档
    lo.equip("body", "b", {"s": 1})
    assert lo.set_bonus()["s"]["tiers"] == 1   # 2 件：第 1 档生效
    lo.equip("hands", "g", {"s": 1})
    assert lo.set_bonus()["s"]["tiers"] == 1   # 3 件：仍第 1 档
    lo.equip("feet", "f", {"s": 1})
    assert lo.set_bonus()["s"]["tiers"] == 2   # 4 件：第 2 档生效


def test_default_thresholds():
    lo = make()
    for slot, item in zip(lo.slots(), "abcd"):
        lo.equip(slot, item, {"s": 1})
    bonus = lo.set_bonus()["s"]
    assert bonus["thresholds"] == loadout.DEFAULT_SET_THRESHOLDS
    assert bonus["tiers"] == 2  # 4 件 ≥ 2、4 两档，未达 6 件档


# ---- 方案切换必须原子 ----

def test_switch_applies_all_or_nothing_on_success():
    lo = make()
    lo.equip("head", "old", {"s": 1})
    assert lo.switch([("body", "b", {"t": 2}), ("feet", "f", {"t": 1})]) is True
    # 全生效：旧装备被替换，新装备全部就位
    assert lo.equipped() == {"body": "b", "feet": "f"}
    assert lo.stats() == {"t": 3}


def test_switch_invalid_slot_leaves_state_untouched():
    lo = make()
    lo.equip("head", "old", {"s": 1})
    before_eq, before_stats = lo.equipped(), lo.stats()
    with pytest.raises(InvalidSlotError):
        lo.switch([("body", "b"), ("zz", "x")])
    assert lo.equipped() == before_eq
    assert lo.stats() == before_stats


def test_switch_invalid_item_leaves_state_untouched():
    lo = make()
    lo.equip("head", "old", {"s": 1})
    before_eq, before_stats = lo.equipped(), lo.stats()
    with pytest.raises(InvalidItemError):
        lo.switch([("body", "")])
    assert lo.equipped() == before_eq
    assert lo.stats() == before_stats


def test_switch_internal_conflict_atomic():
    lo = make()
    lo.equip("head", "old", {"s": 1})
    before_eq, before_stats = lo.equipped(), lo.stats()
    # 方案内部同槽位冲突 → 拒绝且不生效
    assert lo.switch([("body", "b1"), ("body", "b2")]) is False
    assert lo.last_conflict == ("body", "b1", "b2")
    assert lo.equipped() == before_eq
    assert lo.stats() == before_stats


# ---- 性能：1 万次切换不超过 500 ms ----

def test_10k_switches_under_500ms():
    lo = make()
    plan_a = [("head", "h", {"s": 1}), ("body", "b", {"s": 1})]
    plan_b = [("hands", "g", {"t": 1}), ("feet", "f", {"t": 1})]
    start = time.perf_counter()
    for i in range(10000):
        assert lo.switch(plan_a if i % 2 == 0 else plan_b) is True
    elapsed = time.perf_counter() - start
    assert elapsed < 0.5, "1 万次切换耗时 %.3fs 超过 500ms" % elapsed
