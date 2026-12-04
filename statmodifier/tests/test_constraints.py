"""statmodifier 约束可测性测试（对应题面「三阶段栈 + 来源互斥 + 快照回滚」）。

这些测试独立于实现编写参考公式/参考递归，覆盖：
- 基础值 → 加算 → 乘算 三阶段结算，且与逐修饰递归应用一致（≤1e-9）；
- 乘算逐项相乘，与解析式 (base + Σadd) * Πmul 一致（≤1e-9）；
- 同来源组只取最强一条；同优先级（同排序键）按加入序稳定；
- 快照/回滚后与全量重建一致（≤1e-9）；
- 10 万次求值 ≤ 500 ms；
- 非法阶段与非法来源组抛出可区分的异常类型（且都可按 ValueError 捕获）。
"""

import random
import time

import pytest

import statmodifier
from statmodifier import (
    InvalidModifierValueError,
    InvalidNameError,
    InvalidSourceGroupError,
    InvalidStageError,
    SnapshotError,
    StatModifier,
    StatModifierError,
)

EPS = 1e-9


def close(a, b, eps=EPS):
    return abs(a - b) <= eps


# ---------------------------------------------------------------------------
# 独立参考实现
# ---------------------------------------------------------------------------

def ref_settle(base, active):
    """三阶段参考结算：active 为 (stage, value) 序列（已完成来源组选择）。

    先按栈序做完全部加算，再按栈序逐项乘算——即「逐修饰递归应用」的
    三阶段版本；同时给出解析式结果。
    """
    add_sum = 0.0
    mul_product = 1.0
    for stage, value in active:
        if stage == "add":
            add_sum += value
        else:
            mul_product *= value
    analytic = (float(base) + add_sum) * mul_product

    phase = [(s, v) for s, v in active if s == "add"] + \
            [(s, v) for s, v in active if s == "mul"]

    def rec(i, acc):
        if i == len(phase):
            return acc
        stage, value = phase[i]
        return rec(i + 1, acc + value if stage == "add" else acc * value)

    recursive = rec(0, float(base))
    return analytic, recursive


def ref_select_winners(records):
    """暴力来源组选择：组内按 (priority, value) 取最大，同键保留最早。"""
    winners = {}
    for record in records:  # 记录按加入序排列
        group = record.group
        if group is None:
            continue
        key = (record.priority, record.value)
        current = winners.get(group)
        if current is None or key > current[0]:
            winners[group] = (key, record)
    return [
        record for record in records
        if record.group is None or winners[record.group][1] is record
    ]


def replay(base, specs, groups=None):
    """按 add() 关键字参数序列全量重建一个 StatModifier。"""
    sm = StatModifier(base, groups=groups)
    for spec in specs:
        sm.add(**spec)
    return sm


# ---------------------------------------------------------------------------
# 三阶段结算与基础语义
# ---------------------------------------------------------------------------

def test_base_value_and_float_type():
    sm = StatModifier(10.0)
    assert sm.value() == 10.0
    assert isinstance(sm.value(), float)
    assert isinstance(StatModifier(3).value(), float)


def test_add_stage_sums():
    sm = StatModifier(10.0)
    assert sm.add("a", "add", 2.0) is True
    assert close(sm.value(), 12.0)


def test_mul_stage_is_direct_factor():
    sm = StatModifier(10.0)
    sm.add("a", "mul", 2.0)
    assert close(sm.value(), 20.0)
    sm2 = StatModifier(10.0)
    sm2.add("a", "mul", 0.5)
    assert close(sm2.value(), 5.0)


def test_three_stage_order_base_add_then_mul():
    # (10 + 1) * 2 = 22；即使乘算先插入，阶段顺序仍固定为 加算→乘算。
    sm = StatModifier(10.0)
    sm.add("a", "add", 1.0)
    sm.add("b", "mul", 2.0)
    assert close(sm.value(), 22.0)

    sm_reversed = StatModifier(10.0)
    sm_reversed.add("b", "mul", 2.0)
    sm_reversed.add("a", "add", 1.0)
    assert close(sm_reversed.value(), 22.0)


def test_stack_accumulates_adds():
    sm = StatModifier(10.0)
    sm.add("a", "add", 1.0)
    sm.add("b", "add", 2.0)
    assert close(sm.value(), 13.0)
    assert [r.name for r in sm.stack()] == ["a", "b"]


def test_multi_mul_itemwise_then_analytic():
    # (10 + 1) * 2 * 1.5 * 0.5 = 16.5
    sm = StatModifier(10.0)
    sm.add("a", "add", 1.0)
    sm.add("m1", "mul", 2.0)
    sm.add("m2", "mul", 1.5)
    sm.add("m3", "mul", 0.5)
    got = sm.value()
    assert close(got, 16.5)
    analytic, recursive = ref_settle(
        10.0, [("add", 1.0), ("mul", 2.0), ("mul", 1.5), ("mul", 0.5)]
    )
    assert close(got, analytic)
    assert close(got, recursive)


@pytest.mark.parametrize("trial", range(300))
def test_settlement_matches_recursive_and_analytic(trial):
    rng = random.Random(1000 + trial)
    base = rng.uniform(1.0, 100.0)
    sm = StatModifier(base)
    raw = []
    for i in range(rng.randint(0, 20)):
        stage = rng.choice(["add", "mul"])
        value = (rng.uniform(-5.0, 5.0) if stage == "add"
                 else rng.uniform(0.7, 1.3))
        group = rng.choice([None, None, "g1", "g2", "g3"])
        priority = rng.choice([0, 0, 1, -1])
        sm.add("m%d" % i, stage, value, group=group, priority=priority)
        raw.append((stage, value, group, priority))

    active_records = ref_select_winners(sm.stack())
    active = [(r.stage, r.value) for r in active_records]
    analytic, recursive = ref_settle(base, active)
    got = sm.value()
    assert close(got, analytic), (trial, got, analytic)
    assert close(got, recursive), (trial, got, recursive)


def test_deterministic_same_input_same_output():
    def build():
        sm = StatModifier(7.5)
        for i in range(12):
            sm.add("n%d" % i, "add" if i % 2 else "mul",
                   0.25 * i if i % 2 else 1.0 + 0.01 * i,
                   group="g%d" % (i % 4), priority=i % 3)
        return sm.value()

    assert build() == build()


# ---------------------------------------------------------------------------
# 来源互斥：最强一条 + 同优先级加入序稳定
# ---------------------------------------------------------------------------

def test_same_group_only_strongest_default_priority():
    sm = StatModifier(10.0)
    sm.add("weak", "add", 1.0, group="buff")
    sm.add("strong", "add", 9.0, group="buff")
    assert sm.group_winner("buff").name == "strong"
    # 只有 +9 生效：10 + 9 = 19（+1 被互斥丢弃）
    assert close(sm.value(), 19.0)
    # 完整栈仍保留两条（修饰栈被维护，落选者可查）
    assert len(sm.stack()) == 2
    assert sm.group_members("buff")[0].name == "weak"


def test_group_mutex_with_mul_and_mixed_stages():
    # 同组内默认优先级下按数值最强：mul 因子 3 胜过 add +2（键 (0,3)>(0,2)）
    sm = StatModifier(10.0)
    sm.add("add_low", "add", 2.0, group="src")
    sm.add("mul_high", "mul", 3.0, group="src")
    assert sm.group_winner("src").name == "mul_high"
    assert close(sm.value(), 30.0)  # 10 * 3


def test_same_priority_and_key_insertion_order_stable():
    # 同优先级且同排序键 → 最早加入者稳定胜出。
    sm = StatModifier(10.0)
    sm.add("first", "add", 2.0, group="tie", priority=0)
    sm.add("second", "mul", 2.0, group="tie", priority=0)
    winner = sm.group_winner("tie")
    assert winner is not None and winner.name == "first"
    # 可通过结算观测稳定性：最早的 add +2 胜出 → 12；
    # 若后者 mul ×2 胜出则会是 20。
    assert close(sm.value(), 12.0)


def test_same_priority_higher_value_wins():
    sm = StatModifier(10.0)
    sm.add("low", "add", 1.0, group="g", priority=5)
    sm.add("high", "add", 8.0, group="g", priority=5)
    assert sm.group_winner("g").name == "high"
    assert close(sm.value(), 18.0)


def test_priority_dominates_strength():
    sm = StatModifier(10.0)
    sm.add("big_low_prio", "add", 100.0, group="g", priority=0)
    sm.add("small_high_prio", "add", 1.0, group="g", priority=9)
    assert sm.group_winner("g").name == "small_high_prio"
    assert close(sm.value(), 11.0)


def test_ungrouped_modifiers_all_active():
    sm = StatModifier(10.0)
    sm.add("a", "add", 1.0)
    sm.add("b", "mul", 2.0)
    sm.add("c", "add", 3.0, group=None)
    # (10 + 1 + 3) * 2 = 28
    assert close(sm.value(), 28.0)
    assert sm.groups() == ()


@pytest.mark.parametrize("trial", range(200))
def test_group_selection_matches_bruteforce(trial):
    rng = random.Random(4242 + trial)
    base = 10.0
    sm = StatModifier(base)
    specs = []
    for i in range(rng.randint(1, 30)):
        stage = rng.choice(["add", "mul"])
        value = rng.uniform(-4, 4) if stage == "add" else rng.uniform(0.8, 1.2)
        spec = dict(
            name="m%d" % i, stage=stage, value=value,
            group=rng.choice([None, "g1", "g2", "g3", "g1"]),
            priority=rng.choice([0, 0, 1, 2]),
        )
        sm.add(**spec)
        specs.append(spec)
    expected_active = ref_select_winners(sm.stack())
    assert [r.name for r in sm.active_stack()] == [r.name for r in expected_active]
    analytic, recursive = ref_settle(
        base, [(r.stage, r.value) for r in expected_active]
    )
    assert close(sm.value(), analytic)
    assert close(sm.value(), recursive)


# ---------------------------------------------------------------------------
# 快照与回滚
# ---------------------------------------------------------------------------

def test_snapshot_rollback_matches_full_rebuild_scripted():
    sm = StatModifier(10.0)
    sm.add("a", "add", 1.0, group="g", priority=0)
    snap = sm.snapshot()
    sm.add("b", "add", 2.0, group="g", priority=1)
    sm.add("c", "mul", 2.0)
    sm.remove("a")
    assert sm.value() != 11.0  # 状态已大幅改变
    sm.rollback(snap)

    rebuilt = replay(10.0, [
        dict(name="a", stage="add", value=1.0, group="g", priority=0),
    ])
    assert close(sm.value(), rebuilt.value())
    assert close(sm.value(), 11.0)
    assert [r.name for r in sm.stack()] == ["a"]


def test_rollback_latest_and_by_id_and_token_independence():
    sm = StatModifier(1.0)
    sm.add("a", "add", 1.0)
    snap1 = sm.snapshot()  # 栈：a
    sm.add("b", "add", 10.0)
    snap2 = sm.snapshot()  # 栈：a,b
    sm.add("c", "add", 100.0)

    sm.rollback()  # 最近快照 snap2 → 1 + 1 + 10 = 12
    assert close(sm.value(), 12.0)
    sm.rollback(snap1)  # 显式令牌 → 2
    assert close(sm.value(), 2.0)
    sm.rollback(snap2.id)  # 按编号 → 12
    assert close(sm.value(), 12.0)

    # 快照持有独立拷贝：之后的修改不影响已保存快照
    sm.add("d", "add", 1000.0)
    assert close(snap1.records[0].value, 1.0)
    assert [r.name for r in snap1.records] == ["a"]


def test_rollback_restores_group_mutex_state():
    sm = StatModifier(10.0)
    sm.add("old_strong", "add", 9.0, group="g")
    snap = sm.snapshot()
    sm.add("new_strong", "add", 99.0, group="g")
    assert close(sm.value(), 109.0)  # 新强者胜出
    sm.rollback(snap)
    assert sm.group_winner("g").name == "old_strong"
    assert close(sm.value(), 19.0)
    rebuilt = StatModifier(10.0)
    rebuilt.add("old_strong", "add", 9.0, group="g")
    assert close(sm.value(), rebuilt.value())


def test_rollback_without_snapshot_raises():
    sm = StatModifier(1.0)
    with pytest.raises(SnapshotError):
        sm.rollback()
    with pytest.raises(ValueError):
        sm.rollback(object())
    with pytest.raises(SnapshotError):
        sm.rollback(999)


@pytest.mark.parametrize("trial", range(60))
def test_random_snapshot_rollback_equals_rebuild(trial):
    rng = random.Random(777 + trial)
    base = rng.uniform(1.0, 50.0)
    sm = StatModifier(base)
    stack = []  # 当前栈规格（name 唯一，同名更新原位替换）
    snapshots = []

    for _step in range(rng.randint(8, 40)):
        action = rng.random()
        if action < 0.55 or not stack:
            name = "n%d" % rng.randint(0, 50)
            stage = rng.choice(["add", "mul"])
            spec = dict(
                name=name,
                stage=stage,
                value=(rng.uniform(-3, 3) if stage == "add"
                       else rng.uniform(0.8, 1.2)),
                group=rng.choice([None, "g1", "g2"]),
                priority=rng.randint(0, 2),
            )
            sm.add(**spec)
            for i, old in enumerate(stack):
                if old["name"] == name:
                    stack[i] = spec
                    break
            else:
                stack.append(spec)
        elif action < 0.75 and stack:
            removed_name = rng.choice(stack)["name"]
            assert sm.remove(removed_name) is True
            stack = [sp for sp in stack if sp["name"] != removed_name]
        elif action < 0.92:
            snapshots.append((sm.snapshot(), list(stack)))
        else:
            if snapshots:
                _snap, specs = rng.choice(snapshots)
                sm.rollback(_snap)
                stack = list(specs)

        rebuilt = replay(base, stack)
        assert close(sm.value(), rebuilt.value()), trial


def test_clone_is_independent_and_equal():
    sm = StatModifier(10.0)
    sm.add("a", "add", 1.0, group="g")
    sm.add("b", "mul", 2.0)
    other = sm.clone()
    assert other is not sm
    assert close(other.value(), sm.value())
    other.add("c", "add", 100.0)
    assert not close(other.value(), sm.value())
    assert sm.has("c") is False


# ---------------------------------------------------------------------------
# 性能：10 万次求值 ≤ 500 ms
# ---------------------------------------------------------------------------

def test_100k_evaluations_under_500ms():
    sm = StatModifier(100.0)
    for i in range(40):
        if i % 2 == 0:
            sm.add("a%d" % i, "add", 0.5 + (i % 7) * 0.25,
                   group="g%d" % (i % 6), priority=i % 3)
        else:
            sm.add("m%d" % i, "mul", 1.0 + (i % 5) * 0.01,
                   group="g%d" % (i % 6), priority=i % 3)
    sm.value()  # 预热/建立缓存
    start = time.perf_counter()
    for _ in range(100_000):
        sm.value()
    elapsed = time.perf_counter() - start
    assert elapsed < 0.5, "10 万次求值耗时 %.3fs，超过 500ms" % elapsed


# ---------------------------------------------------------------------------
# 错误模型：非法阶段 / 非法来源组可区分
# ---------------------------------------------------------------------------

def test_invalid_stage_is_distinct_error():
    sm = StatModifier(10.0)
    with pytest.raises(InvalidStageError):
        sm.add("a", "bogus", 1.0)
    with pytest.raises(InvalidStageError):
        sm.add("a", "base", 1.0)  # 基础值不是阶段
    # 别名阶段可用
    ok = StatModifier(10.0)
    ok.add("a", "multiply", 2.0)
    assert close(ok.value(), 20.0)


def test_invalid_source_group_is_distinct_error():
    sm = StatModifier(10.0)
    with pytest.raises(InvalidSourceGroupError):
        sm.add("a", "add", 1.0, group="")
    with pytest.raises(InvalidSourceGroupError):
        sm.add("a", "add", 1.0, group=123)  # 非字符串
    whitelisted = StatModifier(10.0, groups=("weapon", "armor"))
    whitelisted.add("w", "add", 1, group="weapon")
    with pytest.raises(InvalidSourceGroupError):
        whitelisted.add("x", "add", 1, group="potion")
    # 别名传参同样受校验
    with pytest.raises(InvalidSourceGroupError):
        whitelisted.add("y", "add", 1, source_group="potion")


def test_stage_and_group_errors_are_mutually_distinguishable():
    assert issubclass(InvalidStageError, StatModifierError)
    assert issubclass(InvalidSourceGroupError, StatModifierError)
    assert issubclass(InvalidStageError, ValueError)
    assert issubclass(InvalidSourceGroupError, ValueError)
    assert not issubclass(InvalidSourceGroupError, InvalidStageError)
    assert not issubclass(InvalidStageError, InvalidSourceGroupError)

    sm = StatModifier(10.0, groups=("g",))
    # 同一调用里阶段非法 → 先报阶段错误（校验顺序固定）
    with pytest.raises(InvalidStageError):
        sm.add("a", "nope", 1.0, group="bad-group")
    # 阶段合法、组非法 → 来源组错误
    with pytest.raises(InvalidSourceGroupError):
        sm.add("a", "add", 1.0, group="bad-group")


def test_invalid_value_and_name_errors():
    sm = StatModifier(10.0)
    for bad in (float("nan"), float("inf"), -float("inf")):
        with pytest.raises(InvalidModifierValueError):
            sm.add("a", "add", bad)
    with pytest.raises(InvalidModifierValueError):
        sm.add("a", "add", "not-a-number")
    with pytest.raises(InvalidNameError):
        sm.add("", "add", 1.0)
    with pytest.raises(InvalidNameError):
        sm.add(None, "add", 1.0)
    # 所有错误均可按 ValueError 捕获（骨架 _raises 默认约定）
    with pytest.raises(ValueError):
        sm.add("a", "bad_stage", 1.0)
    with pytest.raises(ValueError):
        sm.add("a", "add", float("nan"))
    with pytest.raises(ValueError):
        sm.add("", "add", 1.0)


def test_package_exports_public_api():
    for name in ("StatModifier", "Modifier", "Snapshot",
                 "InvalidStageError", "InvalidSourceGroupError",
                 "StatModifierError"):
        assert hasattr(statmodifier, name), name
