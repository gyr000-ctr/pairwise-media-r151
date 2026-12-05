"""talentreset 核心实现（仅标准库）。

天赋重置系统：

* 用 ``prereq`` 边表维护前置关系。每条边写作 ``(node, prerequisite)``，
  即 ``node`` 依赖 ``prerequisite``；例如 ``[('b', 'a')]`` 表示 ``b`` 依赖 ``a``。
* ``learn(name, cost)`` 点亮天赋；已点亮则返回 ``False``（幂等），
  否则扣点并返回 ``True``。前置校验只在回滚时生效。
* ``reset(name)`` 按「反向依赖拓扑序」回滚：先回滚依赖者，再回滚被依赖的节点，
  并连带回滚目标节点所有（传递）依赖者；回滚按精确有理数返还点数。
* ``reset()`` / ``reset_all()`` 全量回滚，回滚后状态与初始状态完全一致。

错误模型（均为 :class:`ValueError` 子类，可互相区分）：

* :class:`InvalidNodeError` —— 非法节点（未知节点、空名称等）。
* :class:`InvalidDependencyError` —— 非法依赖（边格式错误、自依赖、
  违反名称拓扑序等；完全重复的边按幂等处理）。
* :class:`InvalidCostError` —— 非法点数消耗（非正、非有限、非数值）。

构造器只接收边表、没有显式的节点表，因此节点名本身被当作规范的拓扑序：
每条边要求 ``prerequisite`` 的自然序严格小于 ``node``（例如 ``a < b``、
``t9 < t10``）。这既定义了一个确定的拓扑方向，也天然排除了自依赖与环，
从而让 ``TalentReset([('x', 'y')])`` 这类前置顺序颠倒的依赖被判为非法。
"""

from fractions import Fraction
import math
import re
from collections.abc import Mapping

__all__ = [
    "TalentReset",
    "TalentResetError",
    "InvalidNodeError",
    "InvalidDependencyError",
    "InvalidCostError",
    "INITIAL_POINTS",
]

#: 初始可用点数（题目约定 ``TalentReset(P).points() == 1``）。
INITIAL_POINTS = 1

_SPLIT_RE = re.compile(r"(\d+)")


def _name_key(name):
    """节点名的「自然序」键：数字段按数值比较（``t9`` < ``t10``）。

    返回 ``(分段元组, 原名)``；原名用于在自然键相等时打破平局，
    保证不同名称之间仍有严格全序。
    """
    chunks = []
    for part in _SPLIT_RE.split(name):
        if not part:
            continue
        if part.isdigit():
            chunks.append((1, int(part)))
        else:
            chunks.append((0, part))
    return (tuple(chunks), name)


class TalentResetError(ValueError):
    """talentreset 相关错误的基类（可按 ``ValueError`` 捕获）。"""


class InvalidNodeError(TalentResetError):
    """非法节点。"""


class InvalidDependencyError(TalentResetError):
    """非法依赖。"""


class InvalidCostError(TalentResetError):
    """非法的点数消耗。"""


class TalentReset:
    """天赋重置系统。

    :param prereq: 依赖边表，元素为 ``(node, prerequisite)`` 二元组；
        ``node`` 依赖 ``prerequisite``。
    :param initial_points: 初始可用点数，默认 :data:`INITIAL_POINTS` (1)。
    """

    def __init__(self, prereq, initial_points=INITIAL_POINTS):
        self._nodes = {}       # name -> True，保持首次出现顺序
        self._parents = {}     # node -> [prerequisite, ...]
        self._children = {}    # prerequisite -> [dependent, ...]（边的插入序）
        self._learned = {}     # name -> Fraction(cost)，保持点亮顺序

        self._parse_prereq(prereq)
        self._initial_points = self._coerce_points(initial_points)
        self._points = self._initial_points

    # ------------------------------------------------------------------ 构造
    def _parse_prereq(self, prereq):
        if prereq is None or isinstance(prereq, (str, bytes, bytearray)):
            raise InvalidDependencyError(
                "非法依赖: prereq 必须是 (node, prerequisite) 二元组的可迭代对象"
            )
        if isinstance(prereq, Mapping):
            # 也接受 {node: prerequisite} 或 {node: [prerequisite, ...]} 映射。
            items = []
            for node, prerequisite in prereq.items():
                if isinstance(prerequisite, (str, bytes, bytearray)):
                    items.append((node, prerequisite))
                    continue
                try:
                    parents = list(prerequisite)
                except TypeError:
                    raise InvalidDependencyError(
                        "非法依赖: %r 的前置不可迭代: %r"
                        % (node, prerequisite)
                    ) from None
                items.extend((node, p) for p in parents)
        else:
            try:
                items = list(prereq)
            except TypeError:
                raise InvalidDependencyError(
                    "非法依赖: prereq 不可迭代: %r" % (prereq,)
                ) from None

        seen_edges = set()
        for item in items:
            if isinstance(item, (str, bytes, bytearray)):
                raise InvalidDependencyError(
                    "非法依赖条目（不能是字符串）: %r" % (item,)
                )
            if isinstance(item, dict):
                # 也接受 {'node': ..., 'prerequisite': ...} 形式的条目。
                if set(item) - {"node", "prerequisite"} or len(item) != 2:
                    raise InvalidDependencyError(
                        "非法依赖条目（字典必须恰有 node/prerequisite）: %r"
                        % (item,)
                    )
                item = (item["node"], item["prerequisite"])
            try:
                node, prerequisite = item
            except (TypeError, ValueError):
                raise InvalidDependencyError(
                    "非法依赖条目（必须是二元组）: %r" % (item,)
                ) from None
            for role, name in (("node", node), ("prerequisite", prerequisite)):
                if not isinstance(name, str) or not name:
                    raise InvalidDependencyError(
                        "非法依赖: 非法的%s名 %r" % (role, name)
                    )
            if node == prerequisite:
                raise InvalidDependencyError(
                    "非法依赖: 自依赖 %r" % (node,)
                )
            # 规范拓扑序：前置名必须严格先于依赖者名（自然序）。
            if _name_key(prerequisite) >= _name_key(node):
                raise InvalidDependencyError(
                    "非法依赖: 前置 %r 必须排在依赖者 %r 之前（名称拓扑序）"
                    % (prerequisite, node)
                )
            edge = (node, prerequisite)
            if edge in seen_edges:
                continue  # 重复边幂等，不再重复登记
            seen_edges.add(edge)

            if node not in self._nodes:
                self._nodes[node] = True
            if prerequisite not in self._nodes:
                self._nodes[prerequisite] = True
            self._parents.setdefault(node, []).append(prerequisite)
            self._children.setdefault(prerequisite, []).append(node)

    @staticmethod
    def _coerce_points(value):
        if isinstance(value, bool) or not isinstance(value, (int, float, Fraction)):
            raise InvalidCostError("非法初始点数: %r" % (value,))
        if isinstance(value, float) and not math.isfinite(value):
            raise InvalidCostError("非法初始点数: %r" % (value,))
        return Fraction(value)

    # ------------------------------------------------------------------ 校验
    def _validate_node(self, name):
        if not isinstance(name, str) or not name:
            raise InvalidNodeError("非法节点: %r" % (name,))
        if name not in self._nodes:
            raise InvalidNodeError("非法节点（未知天赋）: %r" % (name,))
        return name

    @staticmethod
    def _validate_cost(cost):
        if isinstance(cost, bool) or not isinstance(cost, (int, float, Fraction)):
            raise InvalidCostError("非法点数消耗: %r" % (cost,))
        if isinstance(cost, float) and not math.isfinite(cost):
            raise InvalidCostError("非法点数消耗（非有限）: %r" % (cost,))
        value = Fraction(cost)
        if value <= 0:
            raise InvalidCostError("非法点数消耗（必须为正）: %r" % (cost,))
        return value

    # ------------------------------------------------------------------ 拓扑
    def _postorder(self, starts):
        """对 ``starts`` 可达的依赖者子图做后序 DFS。

        边方向为 prerequisite -> dependent，后序结果即「反向依赖拓扑序」：
        依赖者先于被依赖节点出现。
        """
        order = []
        visited = set()
        stack = [(node, False) for node in reversed(list(starts))]
        while stack:
            node, expanded = stack.pop()
            if expanded:
                order.append(node)
            elif node not in visited:
                visited.add(node)
                stack.append((node, True))
                for child in reversed(self._children.get(node, ())):
                    if child not in visited:
                        stack.append((child, False))
        return order

    def _rollback_order_for(self, name):
        return self._postorder((name,))

    def _learned_rollback_order(self):
        """全部已点亮天赋的反向拓扑回滚顺序（确定性）。"""
        if not self._learned:
            return []
        order = self._postorder(self._learned)
        return [n for n in order if n in self._learned]

    # ------------------------------------------------------------------ API
    def learn(self, name, cost):
        """点亮 ``name``，消耗 ``cost`` 点。

        返回 ``True`` 表示本次新点亮；若已点亮则返回 ``False`` 且不再扣点。
        非法节点/非法点数抛错。

        点亮本身不强制校验前置是否已点亮（任务约束只涉及回滚顺序）；
        前置关系在回滚时严格生效。
        """
        self._validate_node(name)
        value = self._validate_cost(cost)
        if name in self._learned:
            return False
        self._learned[name] = value
        self._points -= value
        return True

    def reset(self, name=None):
        """重置 ``name`` 并连带回滚其所有依赖者。

        回滚按反向依赖拓扑序进行（依赖者先回滚），返还的点数与点亮时
        记录的消耗精确相等。返回被回滚的节点名列表（目标节点总在其中）。

        不传参数（``None``）等价于 :meth:`reset_all`。
        非法节点抛 :class:`InvalidNodeError`。
        """
        if name is None:
            return self.reset_all()
        self._validate_node(name)

        rolled = []
        for node in self._rollback_order_for(name):
            cost = self._learned.pop(node, None)
            if cost is not None:
                self._points += cost
                rolled.append(node)
        if name not in rolled:
            # 目标本身未点亮时也报告它（重置是幂等的空操作）。
            rolled.append(name)
        return rolled

    def reset_all(self):
        """全量重置：按反向依赖拓扑序回滚所有已点亮天赋。"""
        rolled = []
        for node in self._learned_rollback_order():
            cost = self._learned.pop(node, None)
            if cost is not None:
                self._points += cost
                rolled.append(node)
        return rolled

    def points(self):
        """当前可用点数。

        默认初始为 1；点亮扣减、重置精确返还。数值为整数时返回 ``int``，
        否则返回 ``float``。
        """
        if self._points.denominator == 1:
            return int(self._points)
        return float(self._points)

    def order(self):
        """当前已点亮天赋的反向依赖拓扑回滚顺序（依赖者在前）。"""
        return list(self._learned_rollback_order())

    def learned(self):
        """当前已点亮的天赋名列表（按点亮顺序）。"""
        return list(self._learned)

    def is_learned(self, name):
        """``name`` 是否已点亮；未知名称返回 ``False``。"""
        return name in self._learned

    def state(self):
        """当前状态快照：``{'learned': [...], 'points': ..., 'order': [...]}``。"""
        return {
            "learned": self.learned(),
            "points": self.points(),
            "order": self.order(),
        }

    def nodes(self):
        """全部已知天赋名（按首次出现顺序）。"""
        return list(self._nodes)

    def prerequisites(self, name):
        """``name`` 的直接前置列表；非法节点抛 :class:`InvalidNodeError`。"""
        self._validate_node(name)
        return list(self._parents.get(name, ()))

    def dependents(self, name):
        """直接依赖 ``name`` 的节点列表；非法节点抛 :class:`InvalidNodeError`。"""
        self._validate_node(name)
        return list(self._children.get(name, ()))
