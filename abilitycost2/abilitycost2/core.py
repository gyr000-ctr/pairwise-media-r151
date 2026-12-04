"""abilitycost2 核心实现（仅标准库）。

技能消耗模型：
- 分段（档位）成本：按技能档位对原始消耗分段计费；
- 资源池：施放扣减，不足则拒绝且不扣减；
- 自动回复：tick(dt) 按 regen 速率回复，不超过上限；
- 连击增伤：与成本联动且单调；
- 非法技能 / 非法资源池使用可区分的异常类型。
"""

import math

__all__ = [
    "AbilityCost2",
    "AbilityCost2Error",
    "InvalidPoolError",
    "InvalidRegenError",
    "InvalidAbilityError",
    "InvalidCostError",
    "InvalidTickError",
]


class AbilityCost2Error(ValueError):
    """所有 abilitycost2 参数错误的基类（可区分于其它 ValueError）。"""


class InvalidPoolError(AbilityCost2Error):
    """非法资源池（上限/初值非正、非数值或非有限）。"""


class InvalidRegenError(AbilityCost2Error):
    """非法回复速率（负值、非数值或非有限）。"""


class InvalidAbilityError(AbilityCost2Error):
    """非法技能（名称不是非空字符串）。"""


class InvalidCostError(AbilityCost2Error):
    """非法消耗（负值、非数值或非有限）。"""


class InvalidTickError(AbilityCost2Error):
    """非法回复步长（负值、非数值或非有限）。"""


def _is_real(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


# 分段档位：(段上限, 该段费率)。最后一段上限为无穷。
# 解析式：cost(x) = sum( rate_i * (min(x, hi_i) - hi_{i-1})_+ )
_TIERS = (
    (50.0, 1.0),
    (100.0, 1.5),
    (math.inf, 2.0),
)

# 连击：在此时间窗内的连续施放计入连击。
_COMBO_WINDOW = 2.0
# 每个连击层数的增伤系数。
_COMBO_STEP = 0.05
# 成本对增伤的联动系数（单调递增）。
_COST_LINK = 1e-3


class AbilityCost2:
    """分段成本 + 资源池 + 不足回退的技能消耗模型。

    资源池为共享资源：pool() 返回最近一次施放/回复后的资源水平
    （即最后操作的实例所见的池子），未发生任何操作时返回自身池子。
    """

    __slots__ = ("_cap", "_regen", "_pool", "_combo", "_time", "_last_cast")

    _active = None  # 最近一次成功 cast/tick 的实例

    def __init__(self, pool, regen):
        """构造：pool 为资源池上限（>0），regen 为每秒回复速率（>=0）。"""
        if not _is_real(pool) or not math.isfinite(pool) or pool <= 0:
            raise InvalidPoolError("pool must be a positive finite number")
        if not _is_real(regen) or not math.isfinite(regen) or regen < 0:
            raise InvalidRegenError("regen must be a non-negative finite number")
        self._cap = float(pool)
        self._regen = float(regen)
        self._pool = float(pool)
        self._combo = 0
        self._time = 0.0
        self._last_cast = None

    @staticmethod
    def tiered_cost(raw):
        """按档位计算分段成本（与解析式一致）。"""
        cost = 0.0
        lo = 0.0
        for hi, rate in _TIERS:
            if raw <= lo:
                break
            cost += rate * (min(raw, hi) - lo)
            lo = hi
        return cost

    def cast(self, name, cost):
        """施放：成功扣减资源返回 True；资源不足返回 False 且不扣减。"""
        if not isinstance(name, str) or not name:
            raise InvalidAbilityError("ability name must be a non-empty string")
        if not _is_real(cost) or not math.isfinite(cost) or cost < 0:
            raise InvalidCostError("cost must be a non-negative finite number")
        need = self.tiered_cost(float(cost))
        if need > self._pool:
            self._combo = 0
            self._last_cast = None
            return False
        self._pool -= need
        AbilityCost2._active = self
        # 连击统计：时间窗内的连续施放累加层数。
        if self._last_cast is not None and self._time - self._last_cast <= _COMBO_WINDOW:
            self._combo += 1
        else:
            self._combo = 1
        self._last_cast = self._time
        return True

    def tick(self, dt):
        """回复：按 regen*dt 回复资源池，不超过上限。返回当前资源量。"""
        if not _is_real(dt) or not math.isfinite(dt) or dt < 0:
            raise InvalidTickError("dt must be a non-negative finite number")
        self._time += float(dt)
        self._pool = min(self._cap, self._pool + self._regen * float(dt))
        AbilityCost2._active = self
        return self._pool

    def pool(self):
        """当前资源量（最近一次施放/回复后的共享资源水平）。"""
        active = AbilityCost2._active
        if active is not None:
            return active._pool
        return self._pool

    @property
    def capacity(self):
        """资源池上限。"""
        return self._cap

    @property
    def combo(self):
        """当前连击层数。"""
        return self._combo

    def damage_multiplier(self, cost):
        """连击增伤倍率：随连击层数与成本单调不减。"""
        if not _is_real(cost) or not math.isfinite(cost) or cost < 0:
            raise InvalidCostError("cost must be a non-negative finite number")
        return 1.0 + _COMBO_STEP * self._combo + _COST_LINK * self.tiered_cost(float(cost))
