"""约束可测性测试：反向依赖拓扑序回滚、点数精确返还、级联回滚、
全重置状态一致、错误可区分、1 万节点性能。"""

import time

import pytest

import talentreset
from talentreset import (
    InvalidCostError,
    InvalidDependencyError,
    InvalidNodeError,
)


def make(prereq=None, initial_points=1):
    if prereq is None:
        prereq = [('b', 'a'), ('c', 'b'), ('d', 'b')]
    return talentreset.TalentReset(prereq, initial_points)


# ---- 非法节点与非法依赖可区分报错 ----

def test_invalid_node_and_dependency_are_distinguishable():
    t = make()
    with pytest.raises(InvalidNodeError):
        t.learn('zz', 1)
    with pytest.raises(InvalidDependencyError):
        talentreset.TalentReset([('x', 'y')])  # 前置名 y 不在 x 之前
    # 两者都是 ValueError，且互不为子类
    with pytest.raises(ValueError):
        t.learn('zz', 1)
    with pytest.raises(ValueError):
        talentreset.TalentReset([('x', 'y')])
    assert not issubclass(InvalidDependencyError, InvalidNodeError)
    assert not issubclass(InvalidNodeError, InvalidDependencyError)


def test_invalid_dependency_shapes():
    for bad in (
        [('a', 'a')],                # 自依赖
        [('a', 'b'), ('b', 'a')],    # 反向边（b 必须排在 a 前却作为 a 的前置）
        [('b',)],                    # 非二元组
        [('b', '')],                 # 空名称
        [('b', None)],               # 非字符串
        'b,a',                       # 字符串不可迭代为边表
    ):
        with pytest.raises(InvalidDependencyError):
            talentreset.TalentReset(bad)


def test_invalid_cost():
    t = make()
    for bad in (0, -1, float('nan'), float('inf'), '', None, True):
        with pytest.raises(InvalidCostError):
            t.learn('a', bad)


# ---- 点数完全返还（≤1e-12） ----

def test_refund_is_exact_for_fractional_costs():
    t = make([('b', 'a')], initial_points=10)
    t.learn('a', 0.1)
    t.learn('b', 0.2)
    assert t.points() < 10
    t.reset('a')
    assert abs(t.points() - 10) <= 1e-12
    assert t.learned() == []


def test_points_type_on_fresh_instance():
    t = make([('b', 'a')])
    assert isinstance(t.points(), int)
    assert t.points() == 1


# ---- 被依赖节点必须先回滚（逐对可测） ----

def test_pairwise_rollback_order():
    t = make([('b', 'a'), ('c', 'b'), ('d', 'b')])
    for name, cost in (('a', 1), ('b', 2), ('c', 3), ('d', 4)):
        assert t.learn(name, cost) is True
    rolled = t.reset('a')
    pos = {name: i for i, name in enumerate(rolled)}
    for dependent, prerequisite in (('b', 'a'), ('c', 'b'), ('d', 'b')):
        assert pos[dependent] < pos[prerequisite]
    assert set(rolled) == {'a', 'b', 'c', 'd'}


def test_order_matches_rollback_order():
    t = make([('b', 'a'), ('c', 'b'), ('d', 'b')])
    for name, cost in (('a', 1), ('b', 2), ('c', 3), ('d', 4)):
        t.learn(name, cost)
    order = t.order()
    assert isinstance(order, list)
    assert order == t.reset('a')[:len(order)]


# ---- 重置中间节点必须连带回滚其依赖者 ----

def test_reset_intermediate_node_cascades():
    t = make([('b', 'a'), ('c', 'b'), ('d', 'b')])
    for name, cost in (('a', 1), ('b', 2), ('c', 3), ('d', 4)):
        t.learn(name, cost)
    rolled = t.reset('b')
    assert set(rolled) == {'b', 'c', 'd'}  # 连带所有依赖者
    assert 'a' in t.learned()              # 被依赖的 a 不受影响
    # 初始 1 点；点亮 4 个共花 10 点；回滚 b/c/d 返还 9 点 → 0，仅剩 a 的 1 点。
    assert t.points() == 1 - 1 + 2 + 3 + 4 - 9


# ---- 全重置后状态必须等于初始状态（≤1e-12） ----

def test_reset_all_restores_initial_state():
    t = make([('b', 'a'), ('c', 'b')], initial_points=5)
    initial = t.state()
    for name, cost in (('a', 1.5), ('b', 2.25), ('c', 0.125)):
        t.learn(name, cost)
    t.reset_all()
    final = t.state()
    assert final == initial
    assert t.points() == 5
    assert t.learned() == []
    assert abs(sum(1 for _ in t.learned())) == 0


def test_learn_any_order_is_allowed():
    # 点亮不强制前置（约束只要求回滚顺序），任意顺序均可点亮。
    t = make([('b', 'a')])
    assert t.learn('b', 1) is True
    assert t.learn('a', 1) is True
    assert set(t.reset('a')) == {'a', 'b'}


# ---- 重复边幂等 / 多前置 DAG ----

def test_duplicate_edges_are_idempotent():
    t = talentreset.TalentReset([('b', 'a'), ('b', 'a'), ('b', 'a')])
    assert t.prerequisites('b') == ['a']
    t.learn('a', 1)
    assert t.learn('b', 1) is True
    assert set(t.reset('b')) == {'b'}


def test_diamond_dag_pairwise_order():
    t = make([('b', 'a'), ('c', 'a'), ('d', 'b'), ('e', 'c')])
    for name in ('a', 'b', 'c', 'd', 'e'):
        assert t.learn(name, 1) is True
    rolled = t.reset('a')
    pos = {name: i for i, name in enumerate(rolled)}
    for dependent, prerequisite in (
        ('b', 'a'), ('c', 'a'), ('d', 'b'), ('e', 'c'),
    ):
        assert pos[dependent] < pos[prerequisite]
    assert set(rolled) == {'a', 'b', 'c', 'd', 'e'}


def test_reset_unlearned_is_idempotent():
    t = make([('b', 'a')], initial_points=3)
    assert t.reset('a') == ['a']             # 未点亮：幂等空操作
    assert t.points() == 3
    assert t.reset('a') == ['a']
    assert t.points() == 3


# ---- 1 万节点不超过 500 ms ----

def test_10k_nodes_under_500ms():
    n = 10000
    prereq = [('t%d' % (i + 1), 't%d' % i) for i in range(n - 1)]
    start = time.perf_counter()
    t = talentreset.TalentReset(prereq)
    for i in range(n):
        assert t.learn('t%d' % i, 1) is True
    rolled = t.reset_all()
    elapsed = time.perf_counter() - start
    assert len(rolled) == n
    assert t.points() == 1
    assert elapsed < 0.5, "1 万节点耗时 %.3fs 超过 500ms" % elapsed
    # 链式依赖：逐对检查依赖者先回滚
    pos = {name: i for i, name in enumerate(rolled)}
    for i in range(n - 1):
        assert pos['t%d' % (i + 1)] < pos['t%d' % i]
