# 角色手册：Planner（规划模型）

**负责人：** _（填名字）_  
**契约版本：** 与仓库根 `tripartite/README.md` 中 `CONTRACT_VERSION` 一致  

## 你负责什么

把总目标（成就）拆成**一条条可检验的小目标**。  
每收到一条 `subgoal_report`，结合自有 `progress`，再输出**恰好一条** `subgoal/v1`。

```text
输入：progress/v1 + subgoal_report/v1
输出：subgoal/v1（1 条）
```

你**不**输出具体 `dig`/`move_to`；那是 Actor 的事。  
你**不**消费全量 Scene；最多在 progress 里留无坐标的 `resource_hints`。

## 必读

- [../docs/INTERFACES.md](../docs/INTERFACES.md) §1 Subgoal、§2 Report、§4 Progress
- 黄金样例：`examples/fixtures/progress.after_table.json` + `report.done.json` → 下一条应是「要石头/石镐」之类，而不是再要工作台
- 校验：`tripartite.subgoal.validate_subgoal` / `validate_report` / `validate_progress`

## 推荐实现路径

| 阶段 | 做法 |
|---|---|
| v0（先交） | 规则依赖图：成就 → 下一里程碑 → 填好 `done_when` 的 Subgoal |
| v1 | 可选：在候选 Subgoal 列表里用 LLM 选一条；或 3B–7B SFT（**等 Actor 占完卡再训**） |
| 教师 | 强模型只离线产计划；以真实 Report 为准，不以教师自称完成为准 |

## 你的目录约定（建议各自建）

```text
planner/                  # 可在本仓库旁或自有分支
  README.md               # 你的训练/规则说明
  deps/                   # 依赖图 JSON（规则 v0）
  train/                  # 若做 SFT
  outputs/
```

训练样本由共用切分产生：

```bash
python -m tripartite.train_split --traces "runs/*/trajectory.jsonl" --out tripartite/sft_data --roles planner
```

## 验收清单（交给队友前勾选）

- [ ] 输出恒能通过 `validate_subgoal`
- [ ] 每次只一条；复杂目标已拆开
- [ ] `done_when` 只用白名单谓词
- [ ] 失败 Report（`blocked`/`unreachable`）会换枝或插前置，不死磕
- [ ] 未改契约，或已走 [COLLAB.md](../docs/COLLAB.md) 改契约流程

## 对接点

| 给你 | 来自 |
|---|---|
| Report + Progress 更新 | Harness |
| 下一条 Subgoal | 你 → Harness → Actor |

有歧义先改 fixtures 讨论，再改模型。
