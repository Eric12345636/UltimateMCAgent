# 角色手册：Perceiver（环境特征模型）

**负责人：** _（填名字）_  
**契约版本：** 与仓库根 `tripartite/README.md` 中 `CONTRACT_VERSION` 一致  

## 你负责什么

把散乱的公开 API 观测（方块列表、实体等）收成 **结构级 Scene**：POI + candidates。  
**不是每步都跑**——按脏触发表事件驱动。

```text
输入：raw_obs_bundle + trigger（如 new_subgoal / find_blocks）
输出：更新 scene/v1 的 pois（及重建 candidates）
```

`self` / `inventory` 由 **Harness 每步 patch**，不是你的模型主输出。  
Planner **不读**你的全量 Scene。

## 必读

- [../docs/INTERFACES.md](../docs/INTERFACES.md) §3 Scene + §3.1 脏刷新触发表
- 黄金样例：`examples/fixtures/scene.oak_tree.json`
- 规则基线已有：`tripartite.scene.cluster_blocks_to_pois`、`should_full_perceive`、`patch_scene`、`apply_full_perceive`

## 推荐实现路径

| 阶段 | 做法 |
|---|---|
| v0（先交） | 规则：同名方块按距离聚类 → `oak_log_cluster` / `ore_vein`；威胁用距离分档 |
| v1 | 可选 1B–3B 只做结构标签/分组；**默认不占 W7900D** |
| 禁止 | 视觉大模型吃游戏截图当主路径（赛事主路径是 API） |

## 脏触发（你要对齐的调用时机）

| 触发 | 是否全量感知 |
|---|---|
| `action_result` | 否（Harness patch） |
| `new_subgoal`（且 stale） | 是 |
| `find_blocks` | 可选 |
| 维度切换 / 重生 / 传送 | 是 |
| `planner_turn` | **否** |

完整表见 INTERFACES §3.1 / 代码 `DIRTY_TRIGGERS`。

## 你的目录约定（建议）

```text
perceiver/
  README.md
  rules/          # v0 聚类参数
  train/          # 若做小模型
  outputs/
```

```bash
python -m tripartite.train_split --traces "runs/*/trajectory.jsonl" --out tripartite/sft_data --roles perceiver
```

## 验收清单

- [ ] 输出 Scene 能通过 `validate_scene`
- [ ] 所有 `pos` / `entity_id` 可追溯到 API（`source` 标明）
- [ ] 不每步全量重跑；尊重 `should_full_perceive`
- [ ] fixtures 中的橡木场景聚类结果合理（可与 `cluster_blocks_to_pois` 对比）
- [ ] 未擅自改 Scene 必填块，或已走改契约流程

## 对接点

| 给你 | 来自 |
|---|---|
| 原始观测 / trigger | Harness |
| Scene（pois/candidates） | 你 → Harness → Actor |
