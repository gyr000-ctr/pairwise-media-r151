# talentreset

## 题面（可直接粘贴）

天赋重置（反向依赖 + 拓扑序回滚 + 点数返还）。约束：必须按反向依赖拓扑序回滚已点天赋，回滚后点数必须完全返还（≤1e-12）；被依赖节点必须先回滚（逐对可测）；重置中间节点必须连带回滚其依赖者（可测）；全重置后状态必须等于初始状态（≤1e-12）；1 万节点不超过 500 ms；非法节点与非法依赖可区分报错。 工作目录为仓库内的 talentreset/。 验收：cd talentreset && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd talentreset && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：游戏开发
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
