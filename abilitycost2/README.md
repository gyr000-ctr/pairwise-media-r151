# abilitycost2

## 题面（可直接粘贴）

技能消耗（分段成本 + 资源池 + 不足回退）。约束：必须按技能档位计算分段资源成本并扣减资源池，成本与解析式 ≤1e-12；资源不足必须拒绝且不扣减（可测）；连击增伤必须与成本联动单调（可测）；资源池必须自动回复且不越上限（可测）；10 万次施放不超过 400 ms；非法技能与非法资源池可区分报错。 工作目录为仓库内的 abilitycost2/。 验收：cd abilitycost2 && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd abilitycost2 && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：游戏开发
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
