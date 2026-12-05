"""约束可测性测试：双向索引、最大值语义、就绪门控、单调递减、边界与性能。"""

import time

import pytest

import cooldownshare
from cooldownshare import (
    InvalidDurationError,
    InvalidGroupError,
    InvalidSkillError,
    InvalidTickError,
)


def make():
    return cooldownshare.CooldownShare()


# ---- 双向索引 ----

def test_bidirectional_index_skill_to_group_and_group_to_skills():
    c = make()
    assert c.trigger("a", "g1", 2.0) is True
    assert c.trigger("x", "g2", 3.0) is True
    assert c.trigger("y", "g1", 1.0) is False  # 组仍冷却：拒绝，不解散索引
    assert c.group_of("a") == "g1"
    assert c.group_of("x") == "g2"
    assert c.group_of("missing") is None
    assert c.skills_of("g1") == ("a",)
    assert c.skills_of("g2") == ("x",)
    assert c.skills_of("nope") == ()
    assert c.groups() == ["g1", "g2"]

    c.tick(2.0)
    assert c.trigger("b", "g1", 1.0) is True
    assert set(c.skills_of("g1")) == {"a", "b"}
    assert set(c.skills_of("g1")) == {"b", "a"}


def test_single_trigger_touches_only_affected_group():
    c = make()
    c.trigger("a", "g1", 0.5)
    c.trigger("x", "g2", 3.0)
    c.trigger("y", "g3", 4.0)
    # g1 到期后再次触发，只应改动 g1 的到期时刻
    c.tick(1.0)
    before = {g: c.remaining(g) for g in c.groups()}
    assert c.trigger("z", "g1", 2.0) is True
    after = {g: c.remaining(g) for g in c.groups()}
    assert abs(after["g1"] - 2.0) <= 1e-12
    for g in ("g2", "g3"):
        assert abs(after[g] - before[g]) <= 1e-12


# ---- 组剩余 = 组内技能剩余最大值 ----

def test_group_remaining_is_max_of_skill_remaining():
    c = make()
    c.trigger("a", "g", 5.0)
    c.trigger("b", "g", 1.0)   # 被拒绝：组未就绪
    assert c.skill_remaining("a") == 5.0
    assert c.remaining("g") == max(c.skill_remaining("a"), c.skill_remaining("b"))
    # 推进后仍相等
    c.tick(2.0)
    assert abs(c.remaining("g") - max(c.skill_remaining("a"), c.skill_remaining("b"))) <= 1e-12


def test_shared_membership_cooldown_within_epsilon():
    c = make()
    c.trigger("a", "g", 5.0)
    c.tick(1.0)
    assert c.trigger("b", "g", 1.0) is False  # 组仍在冷却
    assert abs(c.remaining("g") - 4.0) <= 1e-12


def test_any_member_trigger_cools_whole_group():
    c = make()
    c.trigger("a", "g", 2.0)
    assert c.ready("a") is False
    c.tick(2.0)
    assert c.ready("a") is True
    # 组内另一名成员触发后，所有成员（含 a）重新进入冷却
    c.trigger("b", "g", 3.0)
    assert c.ready("a") is False
    assert c.ready("b") is False
    assert abs(c.remaining("g") - 3.0) <= 1e-12


# ---- 就绪门控 / 拒绝不改变状态 ----

def test_rejected_trigger_does_not_change_any_group_remaining():
    c = make()
    c.trigger("a", "g1", 5.0)
    c.trigger("x", "g2", 2.0)
    snapshot = {g: c.remaining(g) for g in c.groups()}

    assert c.trigger("b", "g1", 9.0) is False   # g1 未就绪
    after = {g: c.remaining(g) for g in c.groups()}
    assert after == snapshot


def test_unknown_skill_into_ready_group_is_accepted():
    c = make()
    assert c.ready("brand_new") is False          # 未登记：无组，无法施放
    assert c.trigger("brand_new", "free", 1.0) is True  # 目标组已就绪 → 允许
    assert c.ready("brand_new") is False          # 刚登记，进入冷却


def test_reject_unknown_group_when_skill_not_ready():
    c = make()
    c.trigger("a", "g1", 4.0)
    # 技能 a 仍在冷却，即便换组也必须拒绝且不改动任何组
    assert c.trigger("a", "g2", 1.0) is False
    assert c.groups() == ["g1"]
    assert c.remaining("g2") == 0.0
    assert abs(c.remaining("g1") - 4.0) <= 1e-12


# ---- 单调递减 ----

def test_remaining_monotonically_decreases_to_zero():
    c = make()
    c.trigger("a", "g", 10.0)
    previous = c.remaining("g")
    for _ in range(10):
        c.tick(1.0)
        value = c.remaining("g")
        assert value < previous
        assert value >= 0.0
        previous = value
    assert c.remaining("g") == 0.0
    assert c.ready("a") is True


def test_large_tick_zeroes_out_and_ready_again():
    c = make()
    c.trigger("a", "g", 2.0)
    c.tick(100.0)
    assert c.remaining("g") == 0.0
    assert c.ready("a") is True
    # 归零后再次触发必须正常生效
    assert c.trigger("a", "g", 1.5) is True
    assert abs(c.remaining("g") - 1.5) <= 1e-12
    assert c.ready("a") is False


# ---- 边界 ----

def test_query_unknown_group_returns_zero():
    c = make()
    assert c.remaining("none") == 0.0
    assert c.remaining("none") == 0.0


def test_empty_skill_or_group_raises():
    c = make()
    with pytest.raises(InvalidSkillError):
        c.trigger("", "g", 1.0)
    with pytest.raises(InvalidGroupError):
        c.trigger("a", "", 1.0)
    with pytest.raises(InvalidGroupError):
        c.remaining("")


def test_duration_must_be_positive():
    c = make()
    with pytest.raises(InvalidDurationError):
        c.trigger("a", "g", 0.0)
    with pytest.raises(InvalidDurationError):
        c.trigger("a", "g", -1.0)


def test_negative_tick_raises():
    c = make()
    with pytest.raises(InvalidTickError):
        c.tick(-1.0)
    c.tick(0.0)  # 0 是合法推进
    assert c.touched_groups() == 0


def test_repeated_trigger_uses_max_not_sum():
    c = make()
    c.trigger("a", "g", 2.0)
    c.tick(1.0)
    # 冷却尚未归零：重复触发被拒绝，剩余不会因为第二次触发而累加
    assert c.trigger("a", "g", 5.0) is False
    assert abs(c.remaining("g") - 1.0) <= 1e-12
    c.tick(1.0)
    assert c.trigger("a", "g", 3.0) is True
    assert abs(c.remaining("g") - 3.0) <= 1e-12


def test_same_skill_repeat_takes_max_remaining():
    c = make()
    c.trigger("a", "g", 2.0)
    c.trigger("a", "g", 5.0)   # 未就绪 → 拒绝
    assert abs(c.remaining("g") - 2.0) <= 1e-12
    c.tick(2.0)
    c.trigger("a", "g", 5.0)   # 归零后生效
    assert abs(c.remaining("g") - 5.0) <= 1e-12


def test_invalid_group_and_invalid_duration_are_distinguishable():
    c = make()
    with pytest.raises(InvalidGroupError):
        c.trigger("a", "", 1.0)
    with pytest.raises(InvalidDurationError):
        c.trigger("a", "g", 0.0)
    assert not issubclass(InvalidGroupError, InvalidDurationError)
    assert not issubclass(InvalidDurationError, InvalidGroupError)
    # 两者都可按 ValueError 捕获
    with pytest.raises(ValueError):
        c.trigger("a", "", 1.0)
    with pytest.raises(ValueError):
        c.trigger("a", "g", 0.0)


# ---- 推进时被更新的组数少于总组数 ----

def test_touched_groups_less_than_total_after_partial_decay():
    c = make()
    c.trigger("a", "g1", 10.0)
    c.trigger("x", "g2", 1.0)
    c.trigger("y", "g3", 5.0)
    assert len(c.groups()) == 3
    c.tick(2.0)          # g2 到期并退出冷却，g1/g3 仍在冷却
    assert c.touched_groups() < len(c.groups())
    c.tick(5.0)          # g1/g3 仍在冷却，g2 已就绪不再被更新
    assert c.touched_groups() < len(c.groups())


def test_touched_zero_when_nothing_cooling():
    c = make()
    c.trigger("a", "g", 2.0)
    c.tick(2.0)
    assert c.touched_groups() == 0


# ---- 性能：10 万次推进 ≤ 120 ms ----

def test_100k_ticks_under_budget():
    c = make()
    c.trigger("a", "g", 10.0)
    start = time.perf_counter()
    for _ in range(100000):
        c.tick(0.0001)
    elapsed = (time.perf_counter() - start) * 1000.0
    assert elapsed < 120.0


def test_100k_ticks_with_many_groups_under_budget():
    c = make()
    for i in range(100):
        c.trigger("s%d" % i, "g%d" % i, 5.0)
    start = time.perf_counter()
    for _ in range(100000):
        c.tick(0.00001)
    elapsed = (time.perf_counter() - start) * 1000.0
    assert elapsed < 120.0
