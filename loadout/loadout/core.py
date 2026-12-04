"""loadout 核心 API（初始未实现，仅标准库）。"""


class Loadout:
    def __init__(self, slots):
        """构造"""
        raise NotImplementedError

    def equip(self, slot, item, sets):
        """装备"""
        raise NotImplementedError

    def stats(self):
        """统计"""
        raise NotImplementedError
