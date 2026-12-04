"""abilitycost2 核心 API（初始未实现，仅标准库）。"""


class AbilityCost2:
    def __init__(self, pool, regen):
        """构造"""
        raise NotImplementedError

    def cast(self, name, cost):
        """施放"""
        raise NotImplementedError

    def tick(self, dt):
        """回复"""
        raise NotImplementedError
