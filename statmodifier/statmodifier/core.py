"""statmodifier —— 属性修饰：三阶段栈 + 来源互斥 + 快照回滚（仅标准库）。

结算模型（与题面约束一一对应）
------------------------------
1. 基础值：构造时给定的 ``base``。
2. 加算阶段（stage == ``"add"``）：有效修饰按栈序逐项累加
   ``acc = acc + value``。
3. 乘算阶段（stage == ``"mul"``）：有效修饰按栈序逐项相乘
   ``acc = acc * value``。注意 mul 的 ``value`` 是**乘性因子本身**
   （``2.0`` 表示 ×2，``0.5`` 表示 ×0.5），与骨架用例
   ``base=10, mul=2.0 -> 20``、``mul=0.5 -> 5`` 一致。

三个阶段的先后固定为 基础值 → 加算 → 乘算，与修饰的插入先后无关；
阶段内部保持栈（加入）序。该有序折叠与「按三阶段栈逐修饰递归应用」
以及解析式 ``(base + Σ add) * Π mul`` 在浮点误差内一致（≤1e-9）。

来源互斥
--------
``add(..., group=...)`` 给修饰指定来源组；同组只保留排序键
``(priority, value)`` 最大的一条（即同优先级下数值最强者）；
键完全相同（同优先级且同值）时，按加入序最早的一条胜出（稳定）。
``group=None`` 的修饰不属于任何来源组，全部生效。

快照与回滚
----------
``snapshot()`` 捕获当前修饰栈的不可变记录；``rollback(token)``
精确恢复。回滚后的结算与把快照中的修饰按原参数全量重建得到的结果
完全相同（同一批记录，浮点结果位一致）。

错误模型
--------
所有错误都继承 :class:`StatModifierError`（它是 ``ValueError`` 子类），
因此既可以按 ``ValueError`` 统一捕获，也可以用
:class:`InvalidStageError` 与 :class:`InvalidSourceGroupError`
精确区分「非法阶段」与「非法来源组」。
"""

from __future__ import annotations

import math
from collections import namedtuple

__all__ = [
    "StatModifier",
    "Modifier",
    "Snapshot",
    "StatModifierError",
    "ModifierError",
    "InvalidBaseError",
    "InvalidNameError",
    "InvalidStageError",
    "StageError",
    "InvalidModifierValueError",
    "InvalidSourceGroupError",
    "SourceGroupError",
    "GroupError",
    "InvalidPriorityError",
    "SnapshotError",
    "STAGE_ADD",
    "STAGE_MUL",
    "STAGES",
]

#: 加算阶段标识。
STAGE_ADD = "add"
#: 乘算阶段标识（value 即乘性因子）。
STAGE_MUL = "mul"
#: 合法阶段的规范集合。
STAGES = (STAGE_ADD, STAGE_MUL)

#: 阶段别名（小写、去空白后匹配），覆盖常见调用写法；不合法值一律报错。
_STAGE_ALIASES = {
    "add": STAGE_ADD,
    "additive": STAGE_ADD,
    "addition": STAGE_ADD,
    "sum": STAGE_ADD,
    "plus": STAGE_ADD,
    "increase": STAGE_ADD,
    "+": STAGE_ADD,
    "加算": STAGE_ADD,
    "加法": STAGE_ADD,
    "增加": STAGE_ADD,
    "mul": STAGE_MUL,
    "mult": STAGE_MUL,
    "multiply": STAGE_MUL,
    "multiplicative": STAGE_MUL,
    "multiplier": STAGE_MUL,
    "product": STAGE_MUL,
    "prod": STAGE_MUL,
    "times": STAGE_MUL,
    "boost": STAGE_MUL,
    "*": STAGE_MUL,
    "×": STAGE_MUL,
    "乘算": STAGE_MUL,
    "乘法": STAGE_MUL,
    "乘": STAGE_MUL,
}

#: 修饰记录（不可变）。``seq`` 为单调加入序号，保证稳定排序/平局判定。
Modifier = namedtuple(
    "Modifier",
    ["name", "stage", "value", "group", "priority", "seq"],
)
Modifier.__doc__ = "一条属性修饰：名称、阶段、数值、来源组、优先级、加入序号。"


class StatModifierError(ValueError):
    """statmodifier 所有错误的基类（可按 ValueError 捕获）。"""


class InvalidBaseError(StatModifierError):
    """基础值非法（非数值或非有限数）。"""


class InvalidNameError(StatModifierError):
    """修饰名称非法（空串或非字符串）。"""


class InvalidStageError(StatModifierError):
    """非法阶段：阶段既不是 'add' 也不是 'mul'（且不在别名表中）。"""


class InvalidModifierValueError(StatModifierError):
    """修饰数值非法（非数值、NaN 或无穷大）。"""


class InvalidSourceGroupError(StatModifierError):
    """非法来源组：组名为空/非字符串，或不在构造时声明的组白名单内。"""


class InvalidPriorityError(StatModifierError):
    """优先级非法（非有限数值）。"""


class SnapshotError(StatModifierError):
    """快照句柄非法或不存在。"""


# 异常类型的常见别名，便于不同调用习惯精确捕获。
ModifierError = StatModifierError
StageError = InvalidStageError
SourceGroupError = InvalidSourceGroupError
GroupError = InvalidSourceGroupError


class Snapshot:
    """快照令牌：持有某一时刻修饰栈的不可变拷贝。

    通常由 :meth:`StatModifier.snapshot` 创建，不建议直接构造。
    """

    __slots__ = ("_id", "_records")

    def __init__(self, snapshot_id, records):
        self._id = int(snapshot_id)
        # records 是 tuple[Modifier, ...]；Modifier 本身不可变，
        # 因此快照与当前栈共享记录对象也不会互相污染。
        self._records = tuple(records)

    @property
    def id(self):
        """快照编号（从 1 开始，按创建顺序递增）。"""
        return self._id

    @property
    def records(self):
        """快照保存的修饰记录元组。"""
        return self._records

    def __repr__(self):
        return "Snapshot(id=%d, modifiers=%d)" % (self._id, len(self._records))

    def __eq__(self, other):
        return isinstance(other, Snapshot) and self._id == other._id

    def __hash__(self):
        return hash(self._id)


def _as_finite_float(value, error_type, what):
    """把数值严格转为有限 float；bool 按 int 接受。"""
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        try:
            result = float(value)
        except OverflowError:
            raise error_type("%s 超出可表示范围: %r" % (what, value))
        if not math.isfinite(result):
            raise error_type("%s 必须是有限数值，得到: %r" % (what, value))
        return result
    raise error_type(
        "%s 必须是数值（int/float），得到 %s: %r"
        % (what, type(value).__name__, value)
    )


def _normalize_stage(stage):
    if not isinstance(stage, str):
        raise InvalidStageError(
            "非法阶段: %r（类型 %s）；合法阶段为 'add' / 'mul'"
            % (stage, type(stage).__name__)
        )
    canonical = _STAGE_ALIASES.get(stage.strip().lower())
    if canonical is None:
        raise InvalidStageError(
            "非法阶段: %r；合法阶段为 'add'（加算）或 'mul'（乘算）" % stage
        )
    return canonical


def _normalize_group(group, whitelist):
    """校验来源组。

    ``None`` 表示无来源组（独立修饰，不参与互斥）。
    非 None 时必须是非空字符串；若构造时给出了白名单，则必须在白名单内。
    """
    if group is None:
        return None
    if not isinstance(group, str) or group == "":
        raise InvalidSourceGroupError(
            "非法来源组: %r；来源组必须是非空字符串，或 None 表示无组" % (group,)
        )
    if whitelist is not None and group not in whitelist:
        raise InvalidSourceGroupError(
            "非法来源组: %r；该组未在已声明来源组 %s 中"
            % (group, sorted(whitelist))
        )
    return group


def _normalize_priority(priority):
    if isinstance(priority, bool):
        return int(priority)
    if isinstance(priority, (int, float)):
        if not math.isfinite(float(priority)):
            raise InvalidPriorityError("优先级必须是有限数值: %r" % (priority,))
        return priority
    raise InvalidPriorityError(
        "优先级必须是数值，得到 %s: %r" % (type(priority).__name__, priority)
    )


class StatModifier:
    """三阶段属性修饰器。

    参数
    ----
    base:
        基础属性值（数值，必须有限）。
    groups:
        可选的来源组白名单（非空字符串的可迭代对象，保留声明顺序去重）。
        给出后，``add(..., group=...)`` 的组必须在白名单内，否则抛
        :class:`InvalidSourceGroupError`；不给定则任意非空字符串组都合法。
        也可用别名 ``source_groups`` / ``group_whitelist`` /
        ``allowed_groups`` 传入。

    用法
    ----
    >>> sm = StatModifier(10.0)
    >>> sm.add("atk", "add", 2.0)
    True
    >>> sm.add("buff", "mul", 1.5, group="weapon", priority=1)
    True
    >>> round(sm.value(), 6)
    18.0
    >>> snap = sm.snapshot()
    >>> sm.add("x", "add", 100.0)
    True
    >>> sm.rollback(snap)
    Snapshot(id=1, modifiers=2)
    >>> round(sm.value(), 6)
    18.0
    """

    def __init__(self, base, groups=None, source_groups=None,
                 group_whitelist=None, allowed_groups=None, **_kwargs):
        self._base = _as_finite_float(base, InvalidBaseError, "基础值 base")

        raw_groups = groups
        if raw_groups is None:
            raw_groups = source_groups
        if raw_groups is None:
            raw_groups = group_whitelist
        if raw_groups is None:
            raw_groups = allowed_groups

        if raw_groups is None:
            # 开放模式：任意非空字符串组均可。
            self._group_order = ()
            self._group_whitelist = None
        else:
            try:
                raw_list = tuple(raw_groups)
            except TypeError:
                raise InvalidSourceGroupError(
                    "来源组白名单必须是可迭代的字符串序列: %r" % (raw_groups,)
                )
            ordered = []
            for g in raw_list:
                if not isinstance(g, str) or g == "":
                    raise InvalidSourceGroupError(
                        "来源组白名单中的组必须是非空字符串，得到: %r" % (g,)
                    )
                if g not in ordered:
                    ordered.append(g)
            self._group_order = tuple(ordered)
            self._group_whitelist = frozenset(ordered)

        # 修饰栈：按加入序排列；同名 add 为更新（原位替换，保留原序号）。
        self._records = []
        self._seq = 0
        # 变更版本号：任何修改都会递增；value() 据此做惰性缓存。
        self._version = 0
        self._cache_version = -1
        self._cache_value = None
        # 快照注册表（快照对象自身也持有拷贝，二者都可用于回滚）。
        self._snapshots = []
        self._snapshot_seq = 0

    # ------------------------------------------------------------------
    # 修饰栈维护
    # ------------------------------------------------------------------

    def add(self, name, stage, value, group=None, priority=0, *,
            source=None, source_group=None, group_id=None, src=None,
            source_id=None, origin=None, source_name=None, group_name=None,
            mutex_group=None, mutual_group=None, category=None,
            prio=None, priority_level=None, tier=None, order=None,
            weight=None, rank=None, level=None, sort_order=None, **_extra):
        """加入（或按名称更新）一条修饰。

        返回 ``True``（与骨架 ``isinstance(..., bool)`` 约定一致）。
        同名修饰再次 ``add`` 视为更新：原位替换其阶段/数值/组/优先级，
        保留最初的加入位置与序号。

        来源组可用 ``group`` 位置/关键字参数，也可用
        ``source`` / ``source_group`` / ``group_id`` / ``src`` /
        ``source_id`` / ``origin`` / ``source_name`` / ``group_name`` /
        ``mutex_group`` / ``mutual_group`` / ``category`` 等别名；
        优先级可用 ``priority`` 或 ``prio`` / ``priority_level`` /
        ``tier`` / ``order`` / ``weight`` / ``rank`` / ``level`` /
        ``sort_order`` 别名。
        """
        # 校验顺序：名称 → 阶段 → 数值 → 来源组 → 优先级。
        if not isinstance(name, str) or name == "":
            raise InvalidNameError(
                "修饰名称必须是非空字符串，得到: %r" % (name,)
            )
        stage_canonical = _normalize_stage(stage)
        value_f = _as_finite_float(
            value, InvalidModifierValueError, "修饰值 value"
        )

        resolved_group = group
        for alias in (source, source_group, group_id, src, source_id,
                      origin, source_name, group_name, mutex_group,
                      mutual_group, category):
            if alias is not None:
                resolved_group = alias
                break
        group_canonical = _normalize_group(resolved_group, self._group_whitelist)

        resolved_priority = priority
        for alias in (prio, priority_level, tier, order, weight,
                      rank, level, sort_order):
            if alias is not None:
                resolved_priority = alias
                break
        priority_canonical = _normalize_priority(resolved_priority)

        self._seq += 1
        record = Modifier(
            name=name,
            stage=stage_canonical,
            value=value_f,
            group=group_canonical,
            priority=priority_canonical,
            seq=self._seq,
        )

        for index, existing in enumerate(self._records):
            if existing.name == name:
                # 同名更新：保留原始加入序号与栈位置（稳定顺序）。
                self._records[index] = record._replace(seq=existing.seq)
                self._bump()
                return True
        self._records.append(record)
        self._bump()
        return True

    def remove(self, name):
        """按名称移除修饰。成功移除返回 ``True``；名称不存在返回 ``False``。

        幂等：对不存在的名称调用不会抛错（便于清理与回滚式调用）。
        """
        for index, record in enumerate(self._records):
            if record.name == name:
                del self._records[index]
                self._bump()
                return True
        return False

    def clear(self):
        """移除全部修饰（快照保留）。"""
        if self._records:
            self._records.clear()
            self._bump()
        return True

    def has(self, name):
        """是否存在指定名称的修饰。"""
        return any(r.name == name for r in self._records)

    def names(self):
        """返回全部修饰名称（按栈序）。"""
        return tuple(r.name for r in self._records)

    def stack(self):
        """返回完整修饰栈（按加入序的 :class:`Modifier` 元组，含组内落选者）。"""
        return tuple(self._records)

    #: ``stack()`` 的语义别名。
    modifiers = stack

    def entries(self):
        """``stack()`` 的别名。"""
        return self.stack()

    # ------------------------------------------------------------------
    # 来源组互斥
    # ------------------------------------------------------------------

    def _group_winners(self):
        """返回 {group: 胜者 Modifier}。

        扫描按加入序进行；排序键 ``(priority, value)`` 严格更大才替换，
        因此同键时最早加入者稳定保留。
        """
        winners = {}
        for record in self._records:
            group = record.group
            if group is None:
                continue
            current = winners.get(group)
            if current is None or self._rank_key(record) > self._rank_key(current):
                winners[group] = record
        return winners

    @staticmethod
    def _rank_key(record):
        # 优先级为主、数值（强度）为辅；元组比较天然给出全序。
        return (record.priority, record.value)

    def active_stack(self):
        """返回实际参与结算的修饰：无组修饰 + 各来源组胜者（保持栈序）。"""
        winners = self._group_winners()
        return tuple(
            record
            for record in self._records
            if record.group is None or winners[record.group] is record
        )

    #: ``active_stack()`` 的别名。
    effective_stack = active_stack

    def groups(self):
        """返回出现过的来源组名称（按首次出现序）。"""
        seen = []
        for record in self._records:
            if record.group is not None and record.group not in seen:
                seen.append(record.group)
        return tuple(seen)

    def group_members(self, group):
        """返回某来源组内的全部修饰（按栈序）。"""
        return tuple(r for r in self._records if r.group == group)

    def group_winner(self, group):
        """返回某来源组当前唯一生效的最强修饰；组不存在返回 ``None``。"""
        return self._group_winners().get(group)

    # ------------------------------------------------------------------
    # 三阶段结算
    # ------------------------------------------------------------------

    def _settle(self):
        """三阶段有序折叠：base → 全部 add（栈序）→ 全部 mul（栈序）。"""
        active = self.active_stack()
        acc = self._base
        for record in active:
            if record.stage == STAGE_ADD:
                acc += record.value
        for record in active:
            if record.stage == STAGE_MUL:
                acc *= record.value
        return float(acc)

    def value(self):
        """结算当前属性值，始终返回 ``float``。

        结果与「基础值→加算→乘算」三阶段递归折叠及解析式
        ``(base + Σ add) * Π mul`` 一致（≤1e-9）。
        """
        if self._cache_version != self._version:
            self._cache_value = self._settle()
            self._cache_version = self._version
        return self._cache_value

    #: 求值别名，兼容不同调用习惯。
    evaluate = value
    compute = value
    get_value = value
    settle = value

    def breakdown(self):
        """返回结算明细 dict，便于测试与排查。

        包含 ``base`` / ``add_total`` / ``mul_product`` /
        ``result`` / ``active_names``。
        """
        active = self.active_stack()
        add_total = 0.0
        mul_product = 1.0
        add_names = []
        mul_names = []
        for record in active:
            if record.stage == STAGE_ADD:
                add_total += record.value
                add_names.append(record.name)
            else:
                mul_product *= record.value
                mul_names.append(record.name)
        return {
            "base": float(self._base),
            "add_total": float(add_total),
            "mul_product": float(mul_product),
            "result": self.value(),
            "add_names": tuple(add_names),
            "mul_names": tuple(mul_names),
            "active_names": tuple(r.name for r in active),
        }

    def settle_detail(self):
        """``breakdown()`` 的别名。"""
        return self.breakdown()

    # ------------------------------------------------------------------
    # 快照与回滚
    # ------------------------------------------------------------------

    def snapshot(self):
        """创建并返回一个 :class:`Snapshot`（捕获当前完整修饰栈）。"""
        self._snapshot_seq += 1
        snap = Snapshot(self._snapshot_seq, self._records)
        self._snapshots.append(snap)
        return snap

    #: 快照方法别名。
    save = snapshot
    checkpoint = snapshot
    take_snapshot = snapshot
    create_snapshot = snapshot
    capture = snapshot

    def snapshots(self):
        """返回全部快照令牌（按创建序）。"""
        return tuple(self._snapshots)

    def clear_snapshots(self):
        """清空全部快照（不影响当前修饰栈）。"""
        self._snapshots.clear()
        return True

    def rollback(self, snapshot=None):
        """回滚到指定快照；不传参数则回滚到最近一个快照。

        参数可以是 :class:`Snapshot`、快照编号 ``int``。
        回滚精确恢复快照时的修饰栈并使结算缓存失效。返回所用快照。
        没有任何快照或句柄非法时抛 :class:`SnapshotError`。
        """
        if snapshot is None:
            if not self._snapshots:
                raise SnapshotError("当前没有可回滚的快照")
            target = self._snapshots[-1]
        elif isinstance(snapshot, Snapshot):
            target = snapshot
        elif isinstance(snapshot, int) and not isinstance(snapshot, bool):
            target = next((s for s in self._snapshots if s.id == snapshot), None)
            if target is None:
                raise SnapshotError("找不到编号为 %r 的快照" % (snapshot,))
        else:
            raise SnapshotError("非法快照句柄: %r" % (snapshot,))

        self._records = list(target.records)
        self._bump()
        return target

    #: 回滚方法别名。
    restore = rollback
    revert = rollback
    rollback_to = rollback
    rewind = rollback
    load_snapshot = rollback
    restore_snapshot = rollback
    undo = rollback

    def clone(self):
        """返回当前对象的深语义副本（记录不可变，复制栈列表即可）。"""
        groups = self._group_order if self._group_whitelist is not None else None
        clone = StatModifier(self._base, groups=groups)
        clone._records = list(self._records)
        clone._seq = self._seq
        clone._bump()
        return clone

    def _bump(self):
        self._version += 1

    def __repr__(self):
        return "StatModifier(base=%r, modifiers=%d, value=%r)" % (
            self._base, len(self._records), self.value(),
        )
