# 三模型通信接口契约 v1

> 已定稿讨论结论的可执行规格。改字段须同步 `schemas/` 与 `tripartite/` 校验代码，并跑 `python -m unittest discover -s tripartite/tests`。

## 0. 总则

- 面向 Model 赛道；固定 Harness 下对比基座 vs 改进模型。
- 不继承 CoE（无 L-obs / SkillBus / tick 控制向量）。
- 复杂目标在 **Planner 内拆解**；一条 Subgoal ≈ 一个可检验终点。
- Planner 每收到 Report 只输出 **一条** Subgoal。
- Actor 输出方案 **A**：绝对 API JSON；`pos` / `entity_id` 必须可追溯到 Scene candidates 或本步合法观察。
- 训练算力保底单卡 W7900D：优先训 Actor；Planner/Perceiver 默认规则。

```mermaid
sequenceDiagram
  participant P as Planner
  participant H as Harness
  participant V as Perceiver
  participant A as Actor
  P->>H: Subgoal
  H->>V: dirty_or_new_goal
  V->>H: SceneState
  loop until Report
    H->>A: Subgoal_Scene_recent
    A->>H: API_JSON
    H->>H: execute_and_patch
  end
  H->>P: Report_plus_ProgressUpdate
```

---

## 1. `subgoal/v1`（Planner → Actor）

### 1.1 字段

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `schema` | string | 是 | 恒为 `subgoal/v1` |
| `subgoal_id` | string | 是 | 唯一 id |
| `rev` | int ≥ 0 | 是 | 更大 rev 作废旧目标 |
| `parent` | object | 是 | `{type, id}`；type ∈ `advancement` \| `item` \| `custom` |
| `intent` | string | 是 | 见下表 |
| `target` | object | 是 | 见下表 |
| `done_when` | object | 是 | 谓词；无则非法 |
| `fail_when` | string[] | 是 | 非空；元素见枚举 |
| `budget` | object | 是 | `timeout_s`, `no_progress_s`, 可选 `max_actions` |
| `hints` | object | 否 | `allowed_actions` / `prefer` / `avoid` / `notes` |
| `context` | object | 否 | `issued_at`, `reason`（日志用） |

**intent**：`obtain` \| `reach` \| `mine` \| `defeat` \| `survive` \| `interact` \| `explore` \| `wait`

**target.kind**：

| kind | 字段 |
|---|---|
| `item` | `name`, `count`≥1 |
| `block` | `name` 或 `names[]`, 可选 `count` |
| `pos` | `pos:[x,y,z]`, 可选 `range`（须来自观测） |
| `entity` | `name` 和/或 `entity_id` |
| `advancement` | `id` |
| `structure` | `label`（POI 标签，坐标由 Scene 解析） |
| `recipe` | `name`, 可选 `count` |
| `procedure` | `name`（封闭名单，见 §1.4） |

### 1.2 `done_when` 谓词白名单

顶层要么是 **单谓词对象**，要么是：

```json
{ "all": [ /* 谓词... */ ] }
```
或
```json
{ "any": [ /* 谓词... */ ] }
```

`all` / `any` 不可与其它键混用。叶子谓词仅允许：

| 键 | 值形状 | 判定来源 |
|---|---|---|
| `inventory_gte` | `{item: count, ...}` | `/inventory` |
| `inventory_delta_gte` | `{item: count, ...}` | 相对 Subgoal 下发时 baseline |
| `advancement_done` | `string` 或 `string[]` | `/advancements` |
| `at_pos` | `{pos:[x,y,z], range?: number}` | `/status` |
| `block_absent` | `{pos:[x,y,z], name?: string}` | `/get_block` |
| `entity_absent` | `{entity_id?: int, name?: string, radius?: number}` | `/get_entities` |
| `health_gte` | number | `/status` |
| `food_gte` | number | `/status` |
| `dimension` | `overworld` \| `nether` \| `the_end` | `/status` |
| `custom_flag` | string | Harness 状态机 |

### 1.3 `fail_when` / `budget`

**fail_when 枚举**：`dead` \| `timeout` \| `no_progress` \| `max_actions` \| `unreachable` \| `missing_precondition` \| `interrupted_severe`

**budget**：`timeout_s` > 0，`no_progress_s` > 0，可选 `max_actions` ≥ 1。

### 1.4 `procedure` 封闭名单（v1）

仅：`smelt_in_furnace` \| `sleep_in_bed` \| `open_craft_and_take`

由 Harness 确定性执行；模型不得发明新 procedure 名。

### 1.5 禁止出现在 Subgoal 中的内容

全背包 dump、全方块列表、具体下一步 API、整张依赖图、无观测来源的坐标、凭据/聊天原文。

---

## 2. `subgoal_report/v1`（Harness → Planner）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `schema` | string | 是 | `subgoal_report/v1` |
| `subgoal_id` | string | 是 | |
| `rev` | int | 是 | |
| `status` | string | 是 | `done` \| `failed` \| `blocked` \| `cancelled` \| `running` |
| `code` | string \| null | 是 | failed/blocked 时非 null；见下 |
| `detail` | object | 否 | `elapsed_s`, `actions`, `final_inventory_delta` 等 |
| `snapshot` | object | 否 | 小状态：`health`, `food`, `pos`, `dim` |

**code 枚举（非穷尽可扩展，校验认下列集合）**：  
`dead` \| `timeout` \| `no_progress` \| `max_actions` \| `missing_tool` \| `missing_ingredients` \| `path_not_found` \| `unreachable` \| `protected_region` \| `api_error` \| `missing_precondition` \| `interrupted_severe` \| `cancelled`

Planner 输入：**Report + 自有 Progress**（不以全量 Scene 为主输入）。

---

## 3. `scene/v1`（Perceiver / Harness → Actor）

| 块 | 写入方 | 说明 |
|---|---|---|
| `schema` | 恒 `scene/v1` | |
| `rev` | Harness | 每次 patch 或 full perceive 递增 |
| `updated_at` | Harness | ISO-8601 |
| `freshness` | Harness | `full_perceive_at`, `patch_at`, `stale` |
| `self` | 每步 patch | pos/dim/health/food/oxygen/ready/hand/empty_slots… |
| `inventory` | 每步 patch | `{item: count}` |
| `threat` | 轻量规则 | `level`: `safe` \| `warn` \| `danger`；可选 `nearest` |
| `pois` | Perceiver | 结构级 POI；`anchor` 须可追溯 API |
| `candidates` | Harness+Perceiver | `blocks` / `entities` / `recipes`；Actor 引用坐标须在此 |
| `memory` | 长期 | `known_types` 等，弱/无坐标 |

### 3.1 脏刷新触发表

| 触发 | 动作 | 成本 |
|---|---|---|
| 每个改状态动作返回后 | patch `self` / `inventory`；轻量 `threat`；删除已挖掉/失效 candidate | 低 |
| 新 Subgoal 下发 | 若 `stale` 或无 full：跑 Perceiver → 更新 `pois`、重建 `candidates` | 高 |
| `find_blocks` / 大范围观察返回 | 合并 blocks；可选局部/全量 perceive | 中–高 |
| 维度切换 / 死亡重生 / 传送 | 清空易失效 candidates；强制 full perceive | 高 |
| `path_not_found` / `blocked` / `no_progress` | 将该目标 candidate 标 dead；可触发 re-perceive | 中 |
| 定时兜底 | 每 N 个改状态动作或每 T 秒：若未 full 则 full | 中 |
| Planner 回合 | **不**跑 Perceiver；只用 Progress | — |

`freshness.stale=true` 时 Actor 应先观察，不应盲用旧坐标。

---

## 4. `progress/v1`（Planner 自维护）

| 字段 | 说明 |
|---|---|
| `schema` | `progress/v1` |
| `rev` | 每次 Report 后更新递增 |
| `focus` | `{type, id}` 当前主攻 |
| `completed_advancements` | 服务端核验 |
| `inventory_key` | 依赖图相关物品子集 |
| `deps` | 里程碑布尔 |
| `last_report` | `{subgoal_id, status, code}` |
| `failures` | `[{node, code, count}]` |
| `resource_hints` | 类型名列表，**无坐标** |
| `budget` | `elapsed_s` 等 |

不发给 Actor。

---

## 5. Actor 输出（方案 A）

```json
{"reason": "短理由", "action": "dig", "args": {"pos": [18, 65, 2], "collect": true}}
```

- `action` 须在 Harness 动作白名单内（与教学包 `mcagent.api` 对齐，另含观察类）。
- 若 `args.pos` 或 `args.entity_id` 存在：必须落在当前 Scene `candidates`（或本步 `observe_allowlist`）内，否则拒执行。
- 轨迹事件类型见 §6。

---

## 6. 轨迹日志格式（JSONL）

每行一个 JSON 对象，`type` 区分：

| type | 字段 | 用途 |
|---|---|---|
| `meta` | `run_id`, `started_at`, `harness_version`, … | 文件头 |
| `subgoal` | `subgoal` | Planner 下发 |
| `scene` | `scene`, `trigger` | full/patch 后快照（可采样） |
| `trace` | `observation`（Actor 输入摘要）, `decision`, `result`, `error` | Actor 一步 |
| `report` | `report`, `progress` | Subgoal 结束 |
| `complete` | `ok`, `task`, … | episode 结束 |

`trace` 中 `decision` 必须是方案 A 对象。禁止写入 password/token/聊天原文。

---

## 7. 训练切分

| 数据集 | 样本 | 监督目标 |
|---|---|---|
| Planner | `(progress, report)` | 下一条 `subgoal` |
| Perceiver | `(raw_obs_bundle, trigger)` | `scene` 中 `pois`（+candidates 可选） |
| Actor | `(subgoal, scene, recent)` | `{reason,action,args}` |

按 **完整 episode** 划分 train/valid，避免相邻时间步泄漏。评估：离线格式/动作名准确率；在线固定 Harness 任务成功率。
