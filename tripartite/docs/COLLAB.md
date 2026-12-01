# 三人协作对齐指南

## 分工

| 角色 | 负责模型 | 主交付 | 主契约面 |
|---|---|---|---|
| **P** | Planner | `(progress, report) → subgoal/v1` | 产出 Subgoal；消费 Report + Progress |
| **V** | Perceiver | 脏观测 → `scene/v1` 的 pois/candidates | 产出 Scene（结构部分） |
| **A** | Actor | `(subgoal, scene, recent) → API JSON` | 消费 Subgoal+Scene；产出动作 |

Harness / 轨迹格式 / schema 校验为 **共用层**（本目录 `tripartite/`），三人只读、改契约要走下面流程。

## 对齐原则（必读）

1. **契约先于实现**：改字段先改 [`INTERFACES.md`](INTERFACES.md) + `schemas/` + 校验代码 + fixtures，三人同意后再写模型代码。
2. **只通过 JSON 边界通信**：禁止直接调对方 Python 类内部状态；训练/推理都按消息格式。
3. **单卡 W7900D**：Actor 优先占训；Planner/Perceiver 默认规则，模型版分时排队。
4. **复杂目标由 Planner 拆**：不要把长剧本塞进一条 Subgoal 或让 Actor 自己改总路线。
5. **坐标必须可追溯**：Actor 的 `pos`/`entity_id` 只能来自 Scene candidates 或本步观察。

## 改契约流程

```text
1. 提案：在群里说明要改的字段 + 示例 JSON
2. 改 docs/INTERFACES.md 与 schemas/
3. 改校验代码 + examples/fixtures/
4. 跑：python -m unittest discover -s tripartite/tests -v
       python tripartite/examples/validate_fixtures.py
5. 三人过目角色 README 是否受影响
6. bump CONTRACT_VERSION（见 README）
```

**禁止**：单方面改 `done_when` 谓词、Scene 必填块、Actor 输出字段而不通知。

## 联调顺序（建议）

1. 共用层 fixtures 全绿（不依赖 GPU）
2. P：规则 Planner 能对 `progress+report` 吐合法 Subgoal
3. V：规则 Perceiver 对 `find_blocks` 列表吐 pois
4. A：4B/基座能对 fixtures 吐合法 dig/craft（可用假 Scene）
5. 串起来：一条「原木→木板→工作台」短任务轨迹
6. 再谈各自模型训练与对比实验

## 周会三问（对齐用）

- 本周是否改了契约？版本号？
- 对方 fixtures 是否仍能被你的实现吃下？
- 失败归因：模型错 / Harness 错 / 契约歧义？

## 分享本目录

把整个 `tripartite/` 文件夹（或含它的仓库）发给队友即可。对方只需 Python 3.10+，**无第三方依赖**即可跑校验与单测。模型训练依赖各自环境（W7900D / AIA），不塞进本包。
