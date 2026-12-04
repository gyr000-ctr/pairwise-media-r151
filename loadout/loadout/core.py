"""loadout 核心 API（仅标准库）。

装备方案系统：槽位约束校验 + 套装加成（逐档阈值）+ 原子方案切换。

错误模型（均可按 ValueError 捕获，且可互相区分）：
- InvalidSlotError：非法槽位（未声明的槽位、非法槽位名）。
- InvalidItemError：非法装备（空装备名、非法套装描述等）。

冲突模型：
- 同槽位装备不同物品时 equip 返回 False，不修改任何状态，
  并通过 last_conflict 指出冲突详情 (slot, 当前装备, 尝试装备)。
- 同一装备重复 equip 为幂等操作，返回 True。

原子性：
- switch() 先整体校验整个方案，任一非法即抛错且不改动任何状态；
  方案内部同槽位冲突返回 False 且不改动任何状态；
  校验全部通过后一次性整体生效。
"""

__all__ = [
    "Loadout",
    "LoadoutError",
    "InvalidSlotError",
    "InvalidItemError",
    "DEFAULT_SET_THRESHOLDS",
]


class LoadoutError(ValueError):
    """loadout 相关错误基类（可按 ValueError 捕获）。"""


class InvalidSlotError(LoadoutError):
    """非法槽位。"""


class InvalidItemError(LoadoutError):
    """非法装备。"""


#: 默认套装件数阈值档位：2 / 4 / 6 件逐档生效。
DEFAULT_SET_THRESHOLDS = (2, 4, 6)

_EPS = 1e-9


class Loadout:
    """装备方案。

    slots: 可用槽位的可迭代对象（非空字符串，去重后保留顺序）。
    set_thresholds: 可选，{套装名: 件数阈值序列}，未列出的套装使用
        DEFAULT_SET_THRESHOLDS。
    """

    def __init__(self, slots, set_thresholds=None):
        try:
            slots = tuple(slots)
        except TypeError:
            raise InvalidSlotError("槽位列表不可迭代")
        if not slots:
            raise InvalidSlotError("槽位列表不能为空")
        for s in slots:
            if not isinstance(s, str) or not s:
                raise InvalidSlotError("非法槽位名: %r" % (s,))
        if len(set(slots)) != len(slots):
            raise InvalidSlotError("槽位列表存在重复")
        self._slots = slots
        self._slotset = frozenset(slots)

        self._thresholds = {}
        if set_thresholds is not None:
            if not isinstance(set_thresholds, dict):
                raise InvalidItemError("套装阈值必须是 dict")
            for name, ths in set_thresholds.items():
                if not isinstance(name, str) or not name:
                    raise InvalidItemError("非法套装名: %r" % (name,))
                try:
                    ths = tuple(ths)
                except TypeError:
                    raise InvalidItemError("套装阈值不可迭代: %r" % (name,))
                if not ths:
                    raise InvalidItemError("套装阈值不能为空: %r" % (name,))
                for t in ths:
                    if (not isinstance(t, (int, float)) or isinstance(t, bool)
                            or t <= 0):
                        raise InvalidItemError("非法套装阈值: %r" % (t,))
                self._thresholds[name] = tuple(sorted(set(ths)))

        # slot -> (item, {set_name: count})
        self._equipped = {}
        # set_name -> 累计件数（增量维护，与 stats() 一致）
        self._counts = {}
        # 最近一次冲突详情：(slot, 当前装备, 尝试装备)；无冲突为 None
        self.last_conflict = None

    # ---- 基础查询 ----

    def slots(self):
        """返回声明的槽位元组。"""
        return self._slots

    def equipped(self):
        """返回当前装备的快照 dict：{slot: item}。"""
        return {slot: item for slot, (item, _sets) in self._equipped.items()}

    # ---- 校验 ----

    def _validate_slot(self, slot):
        if not isinstance(slot, str) or not slot or slot not in self._slotset:
            raise InvalidSlotError("非法槽位: %r" % (slot,))

    def _validate_item(self, item):
        if not isinstance(item, str) or not item:
            raise InvalidItemError("非法装备: %r" % (item,))

    def _validate_sets(self, sets):
        if sets is None:
            return {}
        if not isinstance(sets, dict):
            raise InvalidItemError("套装描述必须是 dict: %r" % (sets,))
        out = {}
        for name, n in sets.items():
            if not isinstance(name, str) or not name:
                raise InvalidItemError("非法套装名: %r" % (name,))
            if (not isinstance(n, (int, float)) or isinstance(n, bool)
                    or not n == n or n <= 0):
                raise InvalidItemError("非法套装件数: %r" % (n,))
            out[name] = n
        return out

    # ---- 装备 / 卸下 ----

    def equip(self, slot, item, sets=None):
        """把 item 装备到 slot。

        返回值（bool）表示套装计数是否因本次调用而生效/变化：
        - 装备成功且 sets 非空（套装计数发生变化）→ True；
        - 装备成功但 sets 为空（不影响套装计数，无套装层面的变更）→ False；
        - 同槽位已被不同装备占用（冲突）→ False，不修改任何状态，
          冲突详情写入 last_conflict；
        - 同一装备同一套装描述的重复调用为幂等，按上述规则返回。

        非法槽位抛 InvalidSlotError，非法装备抛 InvalidItemError。
        """
        self._validate_slot(slot)
        self._validate_item(item)
        sets = self._validate_sets(sets)
        cur = self._equipped.get(slot)
        if cur is not None:
            if cur[0] == item and cur[1] == sets:
                self.last_conflict = None
                return bool(sets)  # 幂等
            self.last_conflict = (slot, cur[0], item)
            return False
        self._equipped[slot] = (item, sets)
        for name, n in sets.items():
            self._counts[name] = self._counts.get(name, 0) + n
        self.last_conflict = None
        return bool(sets)

    def unequip(self, slot):
        """卸下 slot 上的装备；成功返回 True，空槽位返回 False。"""
        self._validate_slot(slot)
        cur = self._equipped.pop(slot, None)
        if cur is None:
            return False
        for name, n in cur[1].items():
            left = self._counts[name] - n
            if abs(left) <= _EPS:
                del self._counts[name]
            else:
                self._counts[name] = left
        return True

    # ---- 统计与套装加成 ----

    def stats(self):
        """逐件累加的套装件数（增量维护），返回 {套装名: 件数}。"""
        return dict(self._counts)

    def set_bonus(self):
        """套装加成：按当前装备逐件重算件数，并逐档判定阈值。

        返回 {套装名: {"count": 件数, "tiers": 已生效档位数,
        "thresholds": 阈值元组}}。其中 count 由当前装备重新逐件累加，
        与 stats() 的增量累加结果一致（误差 ≤1e-9）。
        """
        total = {}
        for _item, sets in self._equipped.values():
            for name, n in sets.items():
                total[name] = total.get(name, 0.0) + n
        bonus = {}
        for name, count in total.items():
            ths = self._thresholds.get(name, DEFAULT_SET_THRESHOLDS)
            tiers = sum(1 for t in ths if count + _EPS >= t)
            bonus[name] = {"count": count, "tiers": tiers, "thresholds": ths}
        return bonus

    # ---- 原子方案切换 ----

    def switch(self, plan):
        """原子切换到新方案。

        plan: [(slot, item), ...] 或 [(slot, item, sets), ...]。

        任一槽位/装备非法：抛 InvalidSlotError / InvalidItemError，
            当前状态完全不变。
        方案内部同槽位出现两次（冲突）：返回 False，当前状态完全不变，
            冲突详情写入 last_conflict。
        全部校验通过：一次性整体替换并返回 True。
        """
        if not isinstance(plan, (list, tuple)):
            raise InvalidItemError("方案必须是 list/tuple: %r" % (plan,))
        entries = []
        seen = {}
        for entry in plan:
            if not isinstance(entry, (list, tuple)) or len(entry) not in (2, 3):
                raise InvalidItemError("非法方案条目: %r" % (entry,))
            slot, item = entry[0], entry[1]
            sets = entry[2] if len(entry) == 3 else {}
            self._validate_slot(slot)
            self._validate_item(item)
            sets = self._validate_sets(sets)
            if slot in seen:
                self.last_conflict = (slot, seen[slot], item)
                return False  # 不修改任何状态
            seen[slot] = item
            entries.append((slot, item, sets))
        # 全部校验通过后才生效 —— 原子切换
        self._equipped = {}
        self._counts = {}
        for slot, item, sets in entries:
            self._equipped[slot] = (item, sets)
            for name, n in sets.items():
                self._counts[name] = self._counts.get(name, 0) + n
        self.last_conflict = None
        return True
