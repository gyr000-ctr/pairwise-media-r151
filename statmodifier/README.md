# statmodifier

## 题面（可直接粘贴）

属性修饰（三阶段栈 + 来源互斥 + 快照回滚）。约束：必须按基础值→加算→乘算三阶段结算并维护修饰栈，结算结果与逐修饰递归应用一致（≤1e-9）；乘算必须逐项相乘后再叠加（与解析式 ≤1e-9）；同来源组必须只取最强一条（可测）且同优先级按加入序稳定（可测）；必须支持快照与回滚且回滚后与全量重建一致（≤1e-9）；10 万次求值不超过 500 ms；非法阶段与非法来源组可区分报错。 工作目录为仓库内的 statmodifier/。 验收：cd statmodifier && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd statmodifier && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：游戏开发
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
