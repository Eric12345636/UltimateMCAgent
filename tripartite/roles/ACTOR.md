# 角色手册：Actor（动作模型）

**负责人：** _（填名字）_  
**契约版本：** 与仓库根 `tripartite/README.md` 中 `CONTRACT_VERSION` 一致  

## 你负责什么

在**当前一条** Subgoal 下，根据 Scene + recent，每步输出一个合法赛事 API 动作（方案 A）。

```text
输入：subgoal/v1 + scene/v1 + recent[]
输出：{"reason": str, "action": str, "args": object}
```

你**不**规划下一个成就；Subgoal 完成/失败由 Harness 判定并 Report 给 Planner。

## 必读

- [../docs/INTERFACES.md](../docs/INTERFACES.md) §5 Actor、§6 轨迹
- 黄金样例：
  - `examples/fixtures/subgoal.obtain_table.json`
  - `examples/fixtures/scene.oak_tree.json`
  - `examples/fixtures/actor.dig.json`（`pos` 必须在 scene.candidates.blocks 里）
- 校验：`tripartite.actor.validate_actor_action(decision, scene)`

## 硬约束

- `pos` / `entity_id` 必须落在 `scene.candidates` 或本步 `observe_allowlist`
- 禁止输出 `connect` / `disconnect` / `chat` / `stop`（Harness 保留）
- 动作名与教学包 Harness 对齐：`move_to` `dig` `craft` `place` …

## 推荐实现路径（单卡 W7900D 优先占你）

| 阶段 | 做法 |
|---|---|
| 采数 | 固定规则 Planner + 规则 Perceiver，跑短任务轨迹 |
| 训练 | **Qwen 4B 级 + LoRA**（显存紧再降 1.5B–3B）；ctx≈2k |
| 对比 | 同一 Harness：Base vs LoRA；看任务成功率，不只看 JSON 准确率 |
| 进阶 | 失败恢复轨迹 / 可选动作头（仍解码成方案 A JSON） |

```bash
# 切出 Actor 训练集
python -m tripartite.train_split --traces "runs/*/trajectory.jsonl" --out tripartite/sft_data --roles actor

# 离线格式评估（需自备 OpenAI-compatible 推理）
python -m tripartite.evaluate --role actor --data tripartite/sft_data/actor/valid.jsonl \
  --base-url http://127.0.0.1:8000/v1 --model your-actor

# 在线任务清单模板
python -m tripartite.evaluate --role online-template
```

也可接仓库已有 `model/train_lora.py`，但 **SFT 样本格式**须是 Actor 的 messages（见切分结果）。

## 你的目录约定（建议）

```text
actor/
  README.md
  train/
  outputs/          # LoRA adapter
  eval/
```

## 验收清单

- [ ] 对 fixtures 输出能通过 `validate_actor_action(..., scene)`
- [ ] 无幻觉坐标（随机 pos 会被拒）
- [ ] 提供 Base vs 改进 的离线数字；有条件再给短任务在线成功率
- [ ] 轨迹 JSONL 可用 `TrajectoryWriter` 写出，且能被 `train_split` 吃掉
- [ ] 未改动作 schema，或已走改契约流程

## 对接点

| 给你 | 来自 |
|---|---|
| Subgoal | Planner |
| Scene | Perceiver + Harness patch |
| 一步 API JSON | 你 → Harness 执行 |
