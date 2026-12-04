"""cooldownshare 核心 API（初始未实现，仅标准库）。"""


class CooldownShare:
    def __init__(self,):
        """构造"""
        raise NotImplementedError

    def trigger(self, name, group, dur):
        """触发"""
        raise NotImplementedError

    def ready(self, name):
        """是否就绪"""
        raise NotImplementedError

    def remaining(self, group):
        """组剩余"""
        raise NotImplementedError

    def tick(self, dt):
        """推进"""
        raise NotImplementedError

    def groups(self):
        """组列表"""
        raise NotImplementedError

    def touched_groups(self):
        """上次推进更新的组数"""
        raise NotImplementedError
