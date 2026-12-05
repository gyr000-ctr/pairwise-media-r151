"""cooldownshare 核心 API（仅标准库）。

冷却共享模型：

* 技能按组共享冷却：组内任一技能被触发，同组所有技能同时进入冷却。
* 维护 ``技能 -> 所属组`` 与 ``组 -> 技能集合`` 双向索引，任一触发只改动
  受影响的那一个组（以及该组内技能的到期时刻）。
* 组剩余时间恒等于组内各技能剩余时间的最大值。
* 使用惰性时钟（只累计 ``tick`` 推进的时间），因此推进与触发都不逐组扫描，
  堆中只保留真正需要到期的组条目。
"""

import heapq
import math

__all__ = [
    "CooldownShare",
    "CooldownError",
    "InvalidSkillError",
    "InvalidGroupError",
    "InvalidDurationError",
    "InvalidTickError",
]


class CooldownError(ValueError):
    """所有 cooldownshare 参数错误的基类（同时是 ValueError）。"""


class InvalidSkillError(CooldownError):
    """非法技能名（不是非空字符串）。"""


class InvalidGroupError(CooldownError):
    """非法冷却组名（不是非空字符串）。"""


class InvalidDurationError(CooldownError):
    """非法冷却时长（非数值、非有限或非正）。"""


class InvalidTickError(CooldownError):
    """非法推进时长（非数值、非有限或为负）。"""


def _is_real(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_skill_name(value):
    if not isinstance(value, str) or not value:
        raise InvalidSkillError("非法技能名: %r" % (value,))
    return value


def _check_group_name(value):
    if not isinstance(value, str) or not value:
        raise InvalidGroupError("非法冷却组: %r" % (value,))
    return value


def _check_duration(value):
    if not _is_real(value):
        raise InvalidDurationError("非法冷却时长（必须为数值）: %r" % (value,))
    if not math.isfinite(value):
        raise InvalidDurationError("非法冷却时长（必须有限）: %r" % (value,))
    if value <= 0:
        raise InvalidDurationError("非法冷却时长（必须为正）: %r" % (value,))
    return float(value)


def _check_tick(value):
    if not _is_real(value):
        raise InvalidTickError("非法推进时长（必须为数值）: %r" % (value,))
    if not math.isfinite(value):
        raise InvalidTickError("非法推进时长（必须有限）: %r" % (value,))
    if value < 0:
        raise InvalidTickError("非法推进时长（不能为负）: %r" % (value,))
    return float(value)


class CooldownShare:
    """基于双向索引的组共享冷却表。

    每个实例持有独立的冷却表。所有剩余时间都表示为
    ``绝对到期时刻 - 惰性时钟``，因此查询与推进都是 O(1)/O(log n)。
    """

    def __init__(self, ):
        """构造一个空的冷却共享表。"""
        # 惰性时钟：剩余时间 = 到期时刻 - 当前时钟。
        self._now = 0.0
        # 双向索引。
        self._skill_group = {}      # 技能 -> 所属组
        self._group_skills = {}     # 组 -> 技能集合（保持组的首次登记顺序）
        # 绝对到期时刻。
        self._skill_expiry = {}     # 技能 -> 到期时刻
        self._group_expiry = {}     # 组 -> 到期时刻（= 组内技能到期时刻的最大值）
        # 仍处于冷却中的组 -> (到期时刻, 版本号)，版本号用来让堆中旧条目失效。
        self._active = {}
        self._heap = []
        self._seq = 0
        # 上一次 tick 中随推进被更新的组数。
        self._touched = 0

    # ------------------------------------------------------------------ 查询
    def ready(self, name):
        """技能是否就绪。

        未登记过的技能没有所属组，无法安全施放，视为未就绪。
        """
        _check_skill_name(name)
        expiry = self._skill_expiry.get(name)
        if expiry is None:
            return False
        return expiry <= self._now

    def remaining(self, group):
        """组剩余冷却时间；不存在的组与已到期的组都返回 0.0。"""
        _check_group_name(group)
        expiry = self._group_expiry.get(group)
        if expiry is None:
            return 0.0
        value = expiry - self._now
        return value if value > 0.0 else 0.0

    def groups(self):
        """当前已知的冷却组列表（按首次登记的插入顺序）。"""
        return list(self._group_skills)

    def group_of(self, name):
        """技能所属组；未登记返回 None。"""
        _check_skill_name(name)
        return self._skill_group.get(name)

    def skills_of(self, group):
        """组内技能列表；不存在的组返回空元组。"""
        _check_group_name(group)
        members = self._group_skills.get(group)
        if members is None:
            return ()
        return tuple(members)

    def skill_remaining(self, name):
        """单个技能的剩余冷却时间；未登记或不冷却返回 0.0。"""
        _check_skill_name(name)
        expiry = self._skill_expiry.get(name)
        if expiry is None:
            return 0.0
        value = expiry - self._now
        return value if value > 0.0 else 0.0

    def touched_groups(self):
        """上一次 tick 中仍处于冷却、因而随推进被更新的组数。"""
        return self._touched

    # ------------------------------------------------------------------ 变更
    def trigger(self, name, group, dur):
        """触发技能。

        成功返回 ``True``；技能或其目标组仍在冷却时拒绝并返回 ``False``，
        且不改变任何组的剩余时间。非法输入抛出 ValueError 的子类。
        """
        _check_skill_name(name)
        _check_group_name(group)
        duration = _check_duration(dur)

        now = self._now

        # 就绪门控：技能当前所属组与目标组都必须已就绪。
        current_group = self._skill_group.get(name)
        if current_group is not None:
            expiry = self._group_expiry.get(current_group, 0.0)
            if expiry > now:
                return False
        if self._group_expiry.get(group, 0.0) > now:
            return False

        # 技能改属其他组：先从旧组摘除，保持双向索引与旧组最大值一致。
        if current_group is not None and current_group != group:
            self._detach(name, current_group)

        new_expiry = now + duration

        # 双向索引。
        self._skill_group[name] = group
        members = self._group_skills.get(group)
        if members is None:
            members = self._group_skills[group] = set()
        members.add(name)

        # 组内最大值语义：与组当前到期时刻取最大（冷却已归零即为新到期时刻）。
        old = self._group_expiry.get(group, 0.0)
        group_expiry = old if old > new_expiry else new_expiry
        self._group_expiry[group] = group_expiry

        # 组内任一技能触发 -> 全组进入冷却：每个成员的剩余都抬升到组最大值。
        expiry_map = self._skill_expiry
        for member in members:
            previous = expiry_map.get(member)
            if previous is None or previous < group_expiry:
                expiry_map[member] = group_expiry

        self._seq += 1
        self._active[group] = (group_expiry, self._seq)
        heapq.heappush(self._heap, (group_expiry, self._seq, group))
        return True

    def tick(self, dt):
        """推进时间 ``dt``（秒）；``dt`` 必须非负且有限。"""
        amount = _check_tick(dt)
        if amount == 0.0:
            self._touched = 0
            return

        now = self._now + amount
        self._now = now

        # 只有真正到期的组需要出堆；未到期的组不产生逐组工作。
        heap = self._heap
        active = self._active
        while heap and heap[0][0] <= now:
            expiry, _seq, group = heapq.heappop(heap)
            current = active.get(group)
            if current is not None and current[0] == expiry:
                del active[group]

        # 推进后仍在冷却的组即被更新的组数；已到期返回就绪的组不再更新，
        # 因此空闲组不会被计入。
        self._touched = len(active)

    # ------------------------------------------------------------------ 内部
    def _detach(self, name, group):
        """把技能从所属组移出并重算该组的最大到期时刻。"""
        members = self._group_skills.get(group)
        if members is not None:
            members.discard(name)
        self._skill_expiry.pop(name, None)

        if not members:
            self._group_skills.pop(group, None)
            self._group_expiry.pop(group, None)
            self._active.pop(group, None)
            return

        group_expiry = max(self._skill_expiry.get(m, 0.0) for m in members)
        self._group_expiry[group] = group_expiry
        if group_expiry <= self._now:
            self._active.pop(group, None)
