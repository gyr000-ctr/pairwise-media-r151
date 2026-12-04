"""statmodifier 核心 API（初始未实现，仅标准库）。"""


class StatModifier:
    def __init__(self, base):
        """构造"""
        raise NotImplementedError

    def add(self, name, stage, value):
        """加修饰"""
        raise NotImplementedError

    def value(self):
        """结算"""
        raise NotImplementedError
