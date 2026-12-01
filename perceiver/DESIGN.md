# Perceiver 实现方案（v0 规则引擎 + 可选 v1 模型）

> **实现状态（2026-11-28）**：规则版 v0.1 已落地并通过真机验证，见 [README.md](README.md)。
> 与本文的差异：① §5.1「目标条件化查询」按本阶段要求**未实现**（改为固定半径全扫）；
> ② 规则表落在 `perceiver/rules.py`（Python）而非 `rules/*.json`；③ 共用层未做任何修改，
> §2.2 的 D1（`stale`）在接入 Harness 时再处理；④ D4/D5 等共用层问题由本包在**组装层覆盖**规避。
>
> 对应角色手册：[tripartite/roles/PERCEIVER.md](../tripartite/roles/PERCEIVER.md)
> 契约版本：`CONTRACT_VERSION 1.0.0`（本方案**不改** Scene 必填块；新增内容全为可选字段）
> 结论：**v0 用纯 Python 规则引擎，不占 GPU；v1 模型只在 A/B 证明有净收益时上。** 算法内核与 IO 分离，内核可离线跑测试，不依赖 MC 服。

---

## 0. 一页纸摘要

| 项 | 决定 |
|---|---|
| 输入 | `perceiver_obs/v0`（本文 §3 定义，Harness→Perceiver 内部协议）：status + inventory + 目标相关方块扫描结果 + entities |
| 输出 | `scene/v1` 的**结构部分**：`pois`、`candidates.{blocks,entities,recipes}`、`threat`（覆盖值由 Harness 写入） |
| 核心算法 | 目标条件化的**有限预算扫描** → 归一化 → 按方块族做 **union-find 连通聚类** → 生成 POI（anchor 取成员坐标）→ candidates 回填 `poi` 反链 → 威胁分档 |
| 不做 | 每步全量重跑、截图视觉模型主路径、Planner 的依赖图、Actor 的动作选择、`self`/`inventory` 的写入（Harness patch） |
| 算力 | v0 单核 CPU，全量感知 P95 目标 < 80 ms（不含 API RTT）；v1 1B–3B + LoRA，**默认不占 W7900D** |
| 关键成本闸门 | `should_full_perceive(trigger, scene)`；单次全量感知 API 调用 ≤ 8 次 |

---

## 1. 定位与边界

### 1.1 做什么

把「散乱的公开观测」压成「Actor 能直接引用的结构」：

1. **POI**：把 20–200 个方块观测聚成 ≤ 8 个结构单元（`oak_log_cluster` / `ore_vein` / `crafting_table` 站点 / `crop_patch` / 水源 / 岩浆等）。
2. **candidates**：Actor 的 `pos`/`entity_id` 唯一合法来源（`tripartite/actor.py` 的 grounding 白名单）。
3. **threat**：轻量威胁分档（`safe`/`warn`/`danger`），优先用**免费信号**。
4. **失效**：动作失败/死亡/换维度后，把不可信候选从 Scene 里摘掉。

### 1.2 不做什么（硬边界）

- ❌ 不写 `self` / `inventory`（Harness 每步 patch，见 INTERFACES §3 表）。
- ❌ 不每步跑：`action_result` 与 `planner_turn` 一律 0 次感知（`DIRTY_TRIGGERS` 已定义，见 `tripartite/scene.py:11`）。
- ❌ 不出计划（Planner）、不出动作（Actor）。
- ❌ 不发明坐标：`poi.anchor` 与 `candidates` 里的每个 `pos` 必须来自本次或历史 API 返回（`source: perceive_from_api`）。
- ❌ 截图视觉大模型当主路径（角色手册明文禁止）。

---

## 2. 现状盘点：能复用什么、必须修什么

运行基线（本机已验证）：`python -m unittest tripartite.tests.test_scene_progress test_subgoal test_fixtures` → **13 passed**。
（全量 22 项里 2 项 `test_actor_trajectory`/`test_train_split` 因沙箱 `mkdtemp` 权限失败，与代码无关。）

### 2.1 已存在、直接复用

| 能力 | 位置 | 备注 |
|---|---|---|
| 脏触发表 + 全量闸门 | `tripartite/scene.py:11` `DIRTY_TRIGGERS`、`:168` `should_full_perceive` | 直接当调度入口 |
| Scene 校验 | `tripartite/scene.py:113` `validate_scene` | 输出必须过这道闸 |
| 轻量 patch | `tripartite/scene.py:208` `patch_scene` | 每步 patch / 删死候选 |
| 全量写回 | `tripartite/scene.py:262` `apply_full_perceive` | Harness 侧调用 |
| 聚类 v0 | `tripartite/scene.py:291` `cluster_blocks_to_pois` | **需升级**，见 §2.2 |
| Actor grounding | `tripartite/actor.py:65` | 决定 candidates 必须长什么样 |
| 轨迹与切分 | `tripartite/trajectory.py`、`train_split.py:73` | Perceiver SFT 样本已定义 |

### 2.2 五个必须处理的缺陷（都已定位到行）

| # | 缺陷 | 位置 | 影响 | 方案 |
|---|---|---|---|---|
| D1 | **`freshness.stale` 永远不会被重新置 True** | `patch_scene`（`scene.py:208-259`）只写 `patch_at`；`apply_full_perceive` 置 `stale=False`（`:271`） | `should_full_perceive('new_subgoal', …)` 要求 `stale or full_perceive_at is None`（`:178-180`）→ **整局只有第一条 Subgoal 会重新感知**，之后除非 Harness 实现了 timer 兜底，Scene 永久停在开局 | 在共用层加**加法式**可选参数：`patch_scene(..., stale=None)` + 新函数 `mark_scene_stale(scene)`；由 Harness 计数（N 个动作 / T 秒 / 连续 2 次失败）触发。走 COLLAB 流程，`CONTRACT_VERSION` 1.0.1 |
| D2 | **POI `anchor` 是质心，不是真实方块坐标** | `cluster_blocks_to_pois`（`scene.py:317-320`） | 黄金样例 `scene.oak_tree.json` 的 `anchor: [18.0, 65.0, 2.0]` **恰好等于成员 `b0` 的 `pos`**（质心会是 `[18, 65.5, 2]`），说明样例不是现有规则生成的、且**锚点必须落在可挖的成员坐标上**；质心会落在空气里，Actor 拿去 `dig` 必失败且无法 grounding | anchor = 组内 `dist` 最小的成员坐标（并列取 y 最小、再字典序） |
| D3 | **POI 没有 `dist`/反链**：`dist` 取的是 seed 的 `dist`（`scene.py:327`），`candidates[].poi` 从不回填 | `scene.py:291` | 黄金样例有 `blocks[].poi: "poi_0"`，现有规则不产出；Actor 无法从候选反查 POI，Planner 的 `structure` 目标也没法解析 | 新增 `dist = min(member.dist)`、生成 `poi` 反链、`count`、`poi_key`（稳定 id） |
| D4 | **威胁把动物当威胁**：`_threat_from_entities`（`scene.py:185`）不筛 `type` | `scene.py:256`、`:277` | 一头牛 2 格内 → `danger`，Actor 会误判 | 只喂 hostile（`get_entities` 的 `type=="hostile"`，或名字白名单）；并补 `health`/爆炸物升级规则 |
| D5 | **`get_entities` 的 `id` 与 Scene 的 `entity_id` 不同键** | `scene.py:195` 读 `e['entity_id']`；API 返回 `id`（spec §3.5） | 直接喂原始响应 → `threat.nearest.entity_id = None` | 归一化层统一为 `entity_id`（保留 `id` 兼容 `actor._entity_in_candidates` 的双键判断） |

### 2.3 根目录 `requests.py` 的问题（建议改名并重构，别在 Perceiver 里依赖它）

| 问题 | 说明 |
|---|---|
| **影子模块** | 仓库根 `requests.py` 会遮蔽 PyPI `requests`；任何第三方库 `import requests` 都会拿到这个 shim |
| 明文凭据 | `requests.py:6` 硬编码账号密码；`BASE_URL` 写死 `127.0.0.1:18900`，与 spec 的公网入口 `https://mc-api.windywindie.top/api/v1` 不一致 |
| 静默失败 | `get_data` 裸 `except: return None`（`:58`）；`not ok` 时丢弃 `error.code/message`，无法区分 `busy`/`not_loaded`/`wrong_server` |
| 返回层级 | 返回整个 `{ok,ms,result}`，而不是 `result`；`find_blocks` 反而在失败时 `raise RuntimeError`——两种风格混用 |
| GET 带 body | `session.get(url, json=body)`（`:54`）语义可疑 |

**方案**：新增 `perceiver/mcapi.py`（薄 async 客户端，`aiohttp`），凭据/BaseURL 走环境变量（`MC_API_BASE`、`MC_USER`、`MC_PASS`）；统一返回 `result`，异常统一抛 `ApiError(code, message, extra)`；保留原 `requests.py` 不动（避免影响队友），后期由 Harness owner 决定是否删除。

---

## 3. 输入契约：`perceiver_obs/v0`

**为什么需要它**：INTERFACES §7 只说 Perceiver 输入是 `(raw_obs_bundle, trigger)`，但**从未定义 bundle 长什么样**；`train_split.py:69` 又已经偷偷规定了键名。这个缺口必须先补，否则训练/推理两套输入会漂移。

### 3.1 结构与命名（关键：与 `train_split` 对齐）

`train_split.extract_perceiver_examples`（`train_split.py:59-96`）的取数逻辑：
- 优先 `observation['raw_obs']`；
- 否则从 observation 里挑 `status` / `inventory` / `known_blocks` / `entities` 四个键。

→ **把 bundle 嵌在 `observation.raw_obs` 下，且内部键用这五个名字**，两边就自动兼容：

```jsonc
// trace.observation.raw_obs（Harness 采集时原样落到轨迹）
{
  "schema": "perceiver_obs/v0",
  "trigger": "new_subgoal",              // 与 DIRTY_TRIGGERS 同名
  "subgoal": {                            // 只给目标摘要，不给 done_when 全量（避免 Perceiver 越权判完成）
    "intent": "obtain",
    "target": {"kind": "item", "name": "oak_log", "count": 4}
  },
  "status": { /* GET /status 的 result 原样 */ },
  "inventory": { "oak_log": 1 },          // {item: count} 投影
  "known_blocks": [                       // find_blocks 任一形态归一后的扁平列表
    {"name": "oak_log", "pos": [18, 65, 2], "dist": 8.1, "properties": {"axis": "y"}}
  ],
  "entities": [                           // get_entities 的 result.entities 原样（结构体）
    {"id": 812, "type": "hostile", "name": "zombie", "pos": [12, 64, 3], "dist": 12.5, "health": 20}
  ],
  "scan": {                               // 可选：摘要模式原始结果（决策用，不进 Scene）
    "radius": 32, "scanned": 412,
    "blocks": {"oak_log": {"count": 7, "nearest": [18, 65, 2], "dist": 8.1}}
  },
  "events_tail": [ /* 最近 ≤5 条 /events，用于死亡掉落恢复 */ ],
  "budget": {"max_calls": 8, "deadline_ms": 2000}
}
```

### 3.2 归一化职责（`perceiver/bundle.py`）

`find_blocks` 有个**两个同名不同型的坑**：指定类型时 `result.blocks` 是**数组**，摘要模式时是**对象**（名字→`{count,nearest,dist}`）。归一化层必须：
- `scan.blocks`（对象）→ 只用于「有没有/最近在哪」，不进 candidates；
- `known_blocks`（数组）→ 去重（同 `pos` 保留带 `properties` 的那条）、`dist` 一律**按当前 `self.pos` 重算**（合并旧观测时旧 `dist` 会失效）、`pos` 转 float；
- `entities`：`id → entity_id`，滤 `dist` 非有限数的脏数据；
- 缺 `status`/`inventory` 时标记 `bundle.missing`，由 runner 补抓（离线回放则直接报错，不静默降级）。

---

## 4. 输出规范：POI 与 candidate 字段

schema 允许（`scene.v1.json:34` `pois.items` 只要求 `type: object`；顶层 `additionalProperties: false` **不约束** POI 内部），因此新增字段不破契约、不需要 bump。但**必须与黄金样例对齐**：

### 4.1 POI

```jsonc
{
  "id": "poi_0",                  // 稳定：按 (priority, dist, label) 排序后顺序编号
  "kind": "resource_cluster",     // resource_cluster | station | water_source | crop_patch | bed | hazard
  "label": "oak_log_cluster",     // 词表见 §8.3；ore 族固定 "ore_vein"
  "items": ["oak_log"],           // 组分内出现的方块名（sorted）
  "anchor": [18.0, 65.0, 2.0],    // ★ 成员坐标（dist 最小者），不是质心
  "dist": 8.2,                    // ★ min(member.dist)（样例值；实际按 pos 重算）
  "confidence": 1.0,              // 直接观测 1.0；摘要弱证据 0.6；被截断仍 1.0
  "source": "perceive_from_api",  // 恒定，便于追溯
  "count": 2,                     // 真实成员数（可能 > len(member_ids)）
  "member_ids": ["b0", "b1"],     // 引用 candidates.blocks 的 id
  "poi_key": "overworld|oak_log|[18,65,2]"   // 稳定匹配键（Harness 跨次匹配用）
}
```

### 4.2 candidates

```jsonc
"blocks":   [{"id":"b0","name":"oak_log","pos":[18,65,2],"dist":8.3,"poi":"poi_0",
              "properties":{"axis":"y"}, "fails":0}],
"entities": [{"entity_id":812,"name":"zombie","dist":12.5,"health":20,"type":"hostile"}],
"recipes":  [{"id":"r0","item":"oak_planks","feasible":true},
             {"id":"r1","item":"crafting_table","feasible":false,"missing":["oak_planks"]}]
```

四条**从黄金样例反推的硬约束**（会写进单测）：
1. `anchor` 必须等于某个成员 `pos`（样例 `[18,65,2] == b0.pos`）。
2. `blocks` 按 `(dist↑, y, x, z)` 排序后编号 `b0,b1,…`（样例 `b0`=8.1、`b1`=8.3）。
3. `recipes.feasible` 是**对当前背包的一步直接判定**，不做传递闭包：样例背包只有 `oak_log:1`，`oak_planks` 可行、`crafting_table` 报 `missing:["oak_planks"]`。
4. 样例里的 `dist`（8.2/8.1/8.3）是手写近似值，与 `pos` 计算的 `8.31` 不一致 → **对拍测试只比较结构，不比较浮点 `dist`**。

---

## 5. v0 算法：六步流水线

```
bundle ──①预算&目标条件化查询──▶ API（find_blocks/get_entities）
                         │
bundle ──②归一化──▶ ObsBundle ──③聚类──▶ Components ──④POI──▶ pois + b→poi 映射
                                                              │
                                           ⑤candidates（回填 poi、排序、截断）
                                                              │
                                           ⑥threat + 截断诊断 ──▶ PerceiveResult
```

### 5.1 第①步：目标条件化查询计划（这是 v0 的「智能」所在，也是成本控制点）

不做「固定扫一遍」，而是**先看 Subgoal 要什么，再决定扫什么**：

```python
def plan_queries(subgoal, budget, rules) -> list[Query]:
    fams = families_for(subgoal, rules)        # 见 §8.2：item/block/structure/entity/procedure → 方块族
    if not fams:
        return [Scan(no_types=True, radius=48)]          # explore / survive：只做摘要
    qs = [Scan(no_types=True, radius=min(48, radius_hint(subgoal)))]   # 1 次摘要探底
    # 摘要里命中的族按 (优先级, 最近距离) 排序，最多 3 个族做定向扫描
    for fam in top(fams, k=budget.targeted):
        qs.append(Scan(types=fam.types,          # 一次调用带多个变体（coal_ore + deepslate_coal_ore）
                       radius=fam.radius,         # 逐族半径：树 32 / 矿 24 / 站点 16
                       limit=64,
                       properties=fam.properties, mature=fam.mature))
    if subgoal_wants_entities(subgoal):
        qs.append(Entities(radius=32, types=subgoal.entity_types or ['hostile']))
    return qs[:budget.max_calls]
```

要点：
- **一次 `find_blocks` 可带多个类型名**（spec §3.3 `types` 是数组）→ 把 `coal_ore`/`deepslate_coal_ore` 合成一次调用，省调用数。
- **首轮用摘要模式**（不给 `types`）：1 次调用拿到「附近有什么、最近多远」，避免对不存在的类型白扫 3 次。
- **升级策略**：定向扫描全空且预算还有剩 → 半径 32→48→64 再试一次；仍空则返回 `pois: []`（合法 Scene），由 Planner 走 `explore`。
- **成熟度用服务端过滤**：`find_blocks {types:["wheat"], mature:true}` 比逐个 `get_block` 便宜（0 额外调用）。
- `get_block` 仅用于 1–2 个 anchor 的最终确认（`diggable` / `harvest_tool_ok` / `not_loaded` 重试），列为可选步骤（P2），v0 默认关。

**类别映射表**（`rules/goal_blocks.json`，节选；`dig_from` = 可挖取得，`station` = 需交互）：

| 目标 item | dig_from | station | 备注 |
|---|---|---|---|
| `oak_log` 等 `*_log` | 同名 | — | 名字即方块名，走启发式 |
| `oak_planks` / `stick` | —（合成） | `crafting_table` | 无对应可挖方块 → 只找站点 |
| `crafting_table` / `furnace` / `chest` | 已放置的同名方块 | 同名 | 「有没有现成的」比「能不能合成」更省 |
| `cobblestone` / `stone` | `stone`, `cobblestone` | — | |
| `coal` | `coal_ore`, `deepslate_coal_ore` | — | 多类型合并 1 次调用 |
| `raw_iron` / `iron_ingot` | `iron_ore`, `deepslate_iron_ore` | — | 注意 §11-R2：只返回暴露方块 |
| `wheat` | `wheat`（`mature:true`） | — | |
| `water_bucket` | — | `water` | kind=water_source |
| `bed`（`*_bed`） | 同名 | 同名 | kind=bed |

### 5.2 第②步：归一化

见 §3.2。额外两条：`pos` 一律 float 化（保留原精度），`dist` 一律用当前 `self.pos` 重算并用 `round(…, 1)` 与 API 风格一致。

### 5.3 第③步：按族的 union-find 连通聚类（替换 `cluster_blocks_to_pois`）

```python
def cluster(blocks, params) -> list[list[Block]]:
    # 1) 按 family（默认 = block name）分组；族内按 (dist, pos) 排序保证确定性
    # 2) 并查集链接规则：|dx|,|dz| <= r_xz[name]  且  -1 <= dy <= r_up[name]
    #    树/原木:  r_xz=2, r_up=4   （树干竖直链 + 轻微错位）
    #    矿石:     r_xz=2, r_up=2   （26 邻域小簇）
    #    作物/农田: r_xz=4, r_up=1  （成片）
    #    水:       r_xz=1, r_up=1
    #    其它:     r_xz=2, r_up=1
    # 3) 输出连通分量，按 (min dist, label) 排序
```

相比原版（`scene.py:291`）的改进：**族内链接半径可配**（原版全局 3.0 Chebyshev，会把 4 格外的同族树拆开、也可能把最近的另一棵并进来）、**O(n α(n))**、**顺序确定**（原版依赖输入顺序，输入顺序又依赖 API 返回顺序 → 不可复现）。

### 5.4 第④步：分量 → POI

```python
label = "ore_vein" if family in ORE_FAMILIES else (f"{name}_cluster" if len(g) > 1 else name)
kind  = KIND_BY_FAMILY.get(family, "resource_cluster")
anchor = min(g, key=lambda b: (b.dist, b.pos[1], b.pos[0], b.pos[2])).pos   # ★ 成员坐标
```

- **稳定 id**：用 `poi_key = f"{dim}|{family}|{anchor 取整}"` 与上一版 Scene 的 POI 匹配（重叠率 ≥ 50% 也算同一 POI）→ 命中的复用旧 `id`，否则取下一个空位 `poi_{n}`。目的：Actor/SFT 看到的 id 不抖动，跨次对比可做 diff。
- **截断**：POI 上限 8 个，排序键 `(目标相关性, dist)`；被截掉的 POI 直接丢弃（`diag.truncated_pois` 记数），**不写进 `pois`**——否则 Actor 会被引到一个没有候选坐标的 POI。
- **摘要弱证据 POI**（可选，预算极紧时）：定向扫描 0 命中但摘要显示存在 → 生成 `confidence: 0.6` 的 POI，`anchor = 摘要里的 nearest`，`source: perceive_from_api`。此类 POI 的 anchor **同时**写入 candidates，保证可 grounding。

### 5.5 第⑤步：candidates（含截断优先级）

```python
# 第一遍：每个 POI 至少保一个成员（其 anchor），防止「POI 在、坐标不可用」
# 第二遍：按 (dist, y, x, z) 补到 cap（默认 24）
# 每个 block: {id, name, pos, dist, poi, properties?, fails}
```

- **为什么 cap 是 24**：Actor 上下文约 2k token（`tripartite/roles/ACTOR.md:37`），`scene` 是每步重复输入的大头；24 个方块 ≈ 3 KB JSON。
- entities 上限 8（API 本身最多 40）；`recipes` 上限 12，`feasible=false` 的带 `missing`。
- 候选里保留 `fails`（连续失败次数）供 Actor 回避，比反复 `path_not_found` 便宜。

### 5.6 第⑥步：threat（免费信号优先）

```python
def threat(status, entities, params):
    hostile = [e for e in entities if e.get("type") == "hostile"]      # ★ 修 D4：只吃敌对
    nh = normalize_one(status.get("nearest_hostile"))                   # ★ /status 自带 24 格最近敌对，0 调用
    src = hostile if hostile else ([nh] if nh else [])                  # ★ 没有则 safe，不是 min({})
    if not src:
        return {"level": "safe", "nearest": None}
    nearest = min(src, key=lambda e: e["dist"])
    d, name, hp = nearest["dist"], nearest.get("name"), nearest.get("health") or 20
    if d <= 3 or (d <= 8 and name in EXPLOSIVE) or (hp <= 6 and d <= 8):
        level = "danger"
    elif d <= 8 or (name in EXPLOSIVE and d <= 12):
        level = "warn"
    else:
        level = "safe"
    return {"level": level, "nearest": nearest}
```

- `status.nearest_hostile` 只在 24 格内有敌对时出现（没有则**键缺失**，不是 null）→ 缺失即 `safe`。
- 威胁**不再吃动物**；爆炸物（creeper/tnt）、高威胁名（witch/wither_skeleton/enderman）额外升级。
- 输出的 `threat` 由 Harness 通过 `apply_full_perceive(..., entities=...)` 或 `patch_scene` 写入（Perceiver 只算、不直接改 Scene）。

### 5.7 失效与增量（`perceiver/invalidate.py`）

| 输入 | 动作 |
|---|---|
| `dig` 成功（`result.dug`） | Harness 已 `patch_scene(remove_block_positions=[pos])`；Perceiver 额外把该 POI 的 `count-1`，归零则删 POI |
| `error.code == nothing_to_dig` / `undiggable` | 方块已不在或不可挖 → **删候选**，POI `count-1`（归零删 POI） |
| `error.code == protected_region` | 服务端回滚 = 方块**仍在** → **保留**候选 + `fails += 1`（防死磕，但坐标依然有效） |
| `error.code == not_loaded` | 区块未加载 → **保留**候选，不加 `fails`，下次全量时重试 |
| `error.code ∈ {path_not_found, stalled, out_of_reach}` | 寻路/距离问题，方块大概率还在 → **保留**候选 + `fails += 1`；同一候选连续 2 次才升级为全量重感知 |
| `attack` 返回 `killed` | 删 entity 候选 |
| `/events` 出现 `death` | 清 blocks/entities（掉落物另找工作：`get_entities {types:["item"], radius:16}` 在 `death.dropped_items_at` 附近）、`stale=True` |
| `dimension_changed` / `respawn` / `teleport` | 清空全部 blocks/entities/pois，强制全量（`DIRTY_TRIGGERS` 已声明 high cost） |
| `wrong_server` / `not_connected` / `dead` | 不动 Scene，只 `stale=True`（本轮感知作废） |
| `find_blocks` 触发 | **0 次 API**：把新块并入 candidates（去重、重算 dist）后**整组重聚类**（≤200 块，CPU 无压力），保持 pois 与 candidates 一致 |

---

## 6. 脏触发表落地（Perceiver 视角）

| trigger | 全量？ | Perceiver 动作 | API 调用上限 | 产物 |
|---|---|---|---|---|
| `action_result` | 否 | 只做 D-失效（见 §5.7），**0 次 API** | 0 | patch |
| `new_subgoal`（stale） | 是 | 目标条件化全量（§5.1→§5.6） | 8 | pois+candidates+threat |
| `find_blocks` | 否 | 合并 + 重聚类 | 0 | candidates 更新 |
| `dimension_change` / `respawn` / `teleport` | 是 | 清空 + 全量（先清后建） | 8 | 全新结构 |
| `path_not_found` / `blocked` / `no_progress` | 否（可选全量） | `fails+=1`；连续 2 次才升级为全量 | 0–8 | 候选修剪 |
| `timer_n_actions` / `timer_seconds` | 是（若未 fresh） | 惰性全量 | 8 | 全量 |
| `planner_turn` | **否** | 什么都不做 | 0 | — |

**成本护栏**：`max_calls`（默认 8）与 `deadline_ms`（默认 2000）。默认预算拆解：**2**（status+inventory，Harness 已抓则为 0）+ **1** 摘要 + **≤3** 定向扫描（`budget.targeted=3`）+ **1** entities + **1** 半径升级 = 8。触顶时返回**部分结果** + `confidence` 降级 + `stale=True`（依赖 D1 的修复），下次 trigger 再补。绝不允许「预算超了还静默返回不完整 Scene 且标 fresh」——那会让 Actor 盲用旧坐标（INTERFACES §3.1 末句明确禁止）。

另：观察接口不占动作锁（spec §3），可与动作并发；但**全量感知优先在 `status.busy is None` 时做**，避免挖到一半的中间态被当成「方块还在」。

---

## 7. Harness 集成契约（函数签名）

Perceiver 对 Harness 只暴露 4 个纯函数 + 1 个异步入口（`apply_full_perceive` 的调用权留给 Harness）：

```text
perceiver/                        ← 与 tripartite/ 平级，独立命名空间，不 import MC 服
  DESIGN.md                       ← 本文
  bundle.py                       ← perceiver_obs/v0 归一化（两种 find_blocks 形态、id→entity_id）
  cluster.py                      ← 族内 union-find 连通聚类
  label.py                        ← 分量 → POI（label/kind/anchor/poi_key/confidence）
  candidates.py                   ← POI ↔ candidates 回链、排序、上限截断
  threat.py                       ← 威胁分档（免费信号优先）
  invalidate.py                   ← 动作结果 / 事件 → 候选失效
  builder.py                      ← 唯一纯函数入口 build_scene_update()
  obs.py                          ← 目标条件化查询计划（决定调哪几个接口）
  mcapi.py                        ← aiohttp 薄客户端（env 凭据、ApiError、retry）
  runner.py                       ← 唯一 IO 层：run_full_perceive()
  cli.py                          ← python -m perceiver.cli --replay bundle.json（离线调试）
  rules/*.json                    ← §8 的四张参数/词表
  tests/                          ← 单测（簇/标签/候选/威胁/失效/确定性/对拍/性质）
  outputs/                        ← metrics.json、轨迹摘要、A/B 结论
```

```python
# perceiver/builder.py —— 纯函数，无 IO，可离线单测
@dataclass
class PerceiveResult:
    pois: list[dict]
    blocks: list[dict]
    entities: list[dict] | None      # None = 本次未观测（Harness 保留旧 threat）
    recipes: list[dict] | None
    diag: dict                        # 进 trace.observation.perceive_diag，不进 Scene

def build_scene_update(bundle: dict, *, prev_scene: dict | None = None,
                       rules: Rules = DEFAULT_RULES) -> PerceiveResult: ...

def invalidate_from_result(scene: dict, *, action: str, args: dict,
                           result: dict | None, error: dict | None) -> dict: ...

def merge_blocks(scene: dict, blocks: list[dict]) -> dict: ...      # find_blocks 触发

def apply_status_threat(scene: dict, status: dict) -> dict: ...     # 用 nearest_hostile 兜底

# perceiver/runner.py —— 唯一带 IO 的一层
async def run_full_perceive(api: McApi, *, scene: dict, trigger: str,
                            subgoal: dict | None) -> tuple[dict, dict]: ...  # (new_scene, diag)
```

Harness 侧调用顺序（也决定了轨迹怎么写）：

```python
if should_full_perceive(trigger, scene, force=…):
    scene, diag = await run_full_perceive(api, scene=scene, trigger=trigger, subgoal=sg)
    writer.scene(scene, trigger=trigger)                                  # → Perceiver SFT 目标
    writer.trace(observation={"raw_obs": bundle, "perceive_diag": diag},
                 decision=…, scene=scene)                                 # → Perceiver SFT 输入
```

注意两个 `apply_full_perceive` 的语义坑（`scene.py:262`）：
- `blocks=[]` 会**清空**候选（换维度/重生时要的就是这个）；`blocks=None` 会**保留**旧候选（别在清空场景里误用它）。
- `entities=[]` 会把 threat 设成 `safe`。**没观测到实体时要传 `None`，不要传 `[]`**，再用 `apply_status_threat` 补。

---

## 8. 参数与词表（`perceiver/rules/*.json`）

### 8.1 `cluster_params.json`

```json
{
  "default":  {"r_xz": 2, "r_up": 1},
  "log":      {"r_xz": 2, "r_up": 4, "kind": "resource_cluster"},
  "ore":      {"r_xz": 2, "r_up": 2, "label": "ore_vein"},
  "crop":     {"r_xz": 4, "r_up": 1, "kind": "crop_patch"},
  "water":    {"r_xz": 1, "r_up": 1, "kind": "water_source"},
  "hazard":   {"r_xz": 1, "r_up": 1, "kind": "hazard"},
  "cap_pois": 8, "cap_blocks": 24, "cap_entities": 8, "cap_recipes": 12
}
```

### 8.2 `goal_blocks.json`（item/advancement → 扫描族）

见 §5.1 表；另含 `label_to_families`（Planner 的 `target.kind=="structure"` 用）：

```json
{"label_to_families": {
   "oak_log_cluster": ["oak_log"], "ore_vein": ["*_ore", "deepslate_*_ore"],
   "crafting_table": ["crafting_table"], "furnace": ["furnace"], "crop_patch": ["wheat","carrots"]
}}
```

### 8.3 `labels.json`（**与 Planner 的共享词表**，闭集）

`<name>_cluster`、`ore_vein`、`water_source`、`crop_patch`、`<*_bed>`、`station`、`hazard`。
→ Planner 的 `structure.label` 只能取这个词表里的值，否则 Scene 解析不到坐标。**这份表必须在三人对齐后进 INTERFACES**（见 §12-Q3）。

### 8.4 `recipes.json` / `threat_params.json`

- `recipes.json`：早期 ~20 条（planks/sticks/table/pickaxe/axe/shovel/sword/furnace/chest/torch/ladder/bed/boat…），**直接判定**（不递归），与黄金样例语义一致。
- `threat_params.json`：`radius_danger=3`、`radius_warn=8`、`EXPLOSIVE={creeper,tnt,…}`、`HEALTH_LOW=6`。

---

## 9. 指标与验收

### 9.1 对应 PERCEIVER.md 的五条验收

| 验收项 | 落地物 |
|---|---|
| 输出过 `validate_scene` | 每个 builder 单测断言；随机 bundle 性质测试（无第三方依赖，手写随机生成器） |
| 所有 `pos`/`entity_id` 可追溯 + `source` | 不变式测试：`poi.anchor` ∈ 输入块坐标集合；`candidates` ⊆ 输入；`source == "perceive_from_api"` |
| 不每步重跑 | runner 单测：`action_result`/`planner_turn` → **0 次** API（用 mock client 计数） |
| 橡木场景聚类合理 | 对拍 `cluster_blocks_to_pois` + 黄金样例结构（label/anchor/poi 反链/排序；**不比浮点 dist**） |
| 未擅自改 Scene 必填块 | schema 与 `validate_scene` 一行不改；新增仅在 POI/candidate 内部字段 |

### 9.2 离线指标（`perceiver/outputs/metrics.json`）

| 指标 | 定义 | v0 目标 |
|---|---|---|
| `cluster_ari` | 预测分区 vs 合成世界已知真值分区的调整兰德指数（方块→簇） | ≥ 0.90 |
| `label_accuracy` | 正确 label 的 POI 占比 | ≥ 0.95（词表闭集，规则应接近满分） |
| `anchor_grounded_rate` | `anchor` 落在输入块坐标上的比例 | **1.00**（硬性） |
| `grounding_reject_rate` | Actor 决策被 grounding 拒的比例（在线统计） | < 5% |
| `calls_per_full_perceive` | API 调用数（P50/P95） | ≤ 6 / ≤ 8 |
| `perceive_ms` | 纯 CPU 构建耗时 P95 | < 80 ms |
| `pois_truncated` | 被 8 个上限截掉的 POI 数（诊断） | 观测项 |

ARI 实现 ~15 行纯 Python（配对计数法），`n ≤ 200` 时 O(n²) 完全够用。

### 9.3 在线 A/B（证明 Scene 有用，而不是只证明格式对）

固定 Harness、固定规则 Planner，只改 Perceiver 输出：
- A：`empty_scene`（pois/candidates 空）
- B：规则 Perceiver

对比 `craft_table` / `stone_pickaxe` / `furnace` / `iron_pickaxe` 四个短任务（`evaluate.py:148` `ONLINE_TASKS`）：任务成功率、墙钟时间、API 调用数、死亡数、**Actor 决策拒执行率**。
判据：B 的成功率与拒执行率至少有一项显著优于 A，否则 Perceiver 的价值需要重新论证（不是加模型能解决的）。

---

## 10. 里程碑（按 1 人 / 顺序执行）

| 里程碑 | 内容 | 交付 | 预估 |
|---|---|---|---|
| **M0 对齐** | 补 `perceiver_obs/v0` 到 `docs/`；提 D1 的共用层补丁（`stale`/`threat=` 可选参数，加法式）；与 Planner 敲定 `structure.label` 词表 | 1 份 obs 文档 + 1 个 PR + 词表 | 0.5 天 |
| **M1 规则引擎** | `bundle.py`/`cluster.py`/`label.py`/`candidates.py`/`threat.py`/`invalidate.py`/`builder.py` + 单测（含性质测试、对拍、确定性） | `python -m unittest discover -s perceiver/tests` 全绿；fixtures 对拍通过 | 1.5–2 天 |
| **M2 接入与采数** | `mcapi.py`（env 凭据）+ `obs.py` 查询计划 + `runner.py`；跑 3 条短任务轨迹，落 `raw_obs`；`train_split --roles perceiver` 跑通 | 轨迹 JSONL + 切分产物 | 1 天 |
| **M3 指标** | ARI/label/anchor/成本/延迟；在线 A/B（A vs B 各 10 episode） | `outputs/metrics.json` + 一页结论 | 1 天 |
| **M4 模型（可选，需 M3 判据）** | 1B–3B + LoRA 做**语义标签**（村庄/矿洞/传送门/农田）与**查询计划**，不改分区任务；JSON 不合法一律回退规则输出 | LoRA adapter + Base vs LoRA 对比 | 分时预约 GPU |

**M1 的最先一天**：先写 `cluster.py` + `label.py` + 单测（不需要 API、不需要 GPU、不阻塞任何人），当天就能给 Actor owner 一个可用的假 Scene 生成器。

### 10.1 采数的一个隐藏坑

`train_split.extract_perceiver_examples` 会**跳过 `trigger == "action_result"` 的 scene 事件**（`train_split.py:76-77`）。也就是说 Perceiver 样本量 ≈ **非 action_result 的 Scene 快照数**，而不是步数：一条 5 个子目标的短任务只有 ~5 条样本，且 `dimension`/`timer` 触发几乎不发生。
→ 采集时必须**在每次全量感知后都写 `writer.scene(...)`**，并在 `find_blocks` 合并后按需采样（`trigger="find_blocks"`，切分代码不跳过它）。否则 M2 拿到的是个位数样本。

---

## 11. 风险与对策

| # | 风险 | 影响 | 对策 |
|---|---|---|---|
| R1 | 仓目录**不是 git 仓库**（`git status` → not a repository） | 改契约不可追溯、多人改动互相覆盖 | 建议 `git init` 并首提交；改契约走 COLLAB 流程 |
| R2 | `find_blocks` **只返回暴露方块**（spec §3.3） | 矿脉 POI 只能来自洞穴/断面，地下盲区拿不到 `ore_vein` | 明确写进 `resource_hints` 的能力边界；Planner 用 `explore` 而非指望 Perceiver 透视；不做「挖穿找矿」策略 |
| R3 | `limit` 默认 20、**未写上限**；`find_blocks` 是否按距离排序**未写** | 森林只拿 20 个块 → POI 截断；顺序不确定 → 结果不可复现 | 归一化后**客户端重排**（不依赖服务端顺序）；用 `result.total` 检测截断并记 `diag.truncated`；limit 先试 64，联调验证（§12-Q1） |
| R4 | `not_loaded` / `busy` / `wrong_server` 抖动 | 每次全量感知都可能部分失败 | 失败降级为「保留旧候选 + stale=True」，绝不写空 Scene 冒充 fresh |
| R5 | 死亡循环保护（60 s 内 3 死 → 下线 5 min） | 重生后全量感知如果太贵会拖慢恢复 | 重生路径先只做 `status + summary`（2 次调用），定向扫描延后到下一次 `new_subgoal` |
| R6 | Scene 膨胀挤掉 Actor 上下文 | Actor 性能下降，且表现为「Perceiver 无关」的诡异退化 | 硬上限 `cap_pois/cap_blocks`；`diag.truncated` 进轨迹便于归因 |
| R7 | POI id 抖动 | Actor 无法追踪、SFT 目标不一致 | `poi_key` 稳定匹配 + 确定性排序 |
| R8 | D1 未修 | 整局只感知一次 | M0 必须拿到团队同意；临时兜底：Harness 每 N 个动作 `force=True`（不改共用层也能先跑，但不优雅） |

---

## 12. 需要与队友确认的 6 件事（建议直接拿去周会）

| # | 问题 | 我的建议 |
|---|---|---|
| Q1（Harness） | `find_blocks` 的 `limit` 实际上限、是否按距离排序、摘要模式 `scanned` 语义 | 先按「客户端重排 + limit 64 + `total` 检测截断」实现，联调日实测后回填 |
| Q2（Harness） | `status`/`inventory` 由谁抓？ | Harness 抓（它本来就要用来判 `done_when`），bundle 里透传；Perceiver 只在缺失时补抓 |
| Q3（Planner） | `structure.label` 词表 | 用 §8.3 闭集；Perceiver 产出什么 label，Planner 只能引用什么 |
| Q4（Actor） | candidate 是否消费新字段 `poi` / `fails` / `count` | 建议消费：`poi` 让 Actor「先选结构再选块」，`fails` 防死磕 |
| Q5（共用） | D1：`patch_scene(..., stale=None)` + `mark_scene_stale` + `threat=` 加法式改动 | 三人同意后我提 PR，含单测；`CONTRACT_VERSION` 1.0.1（不改 JSON 契约） |
| Q6（共用） | `evaluate.eval_perceiver_offline` 只检查「`pois` 是 list」，太弱 | 增加 `anchor_grounded_rate` / `label_accuracy` / `cluster_ari`（加法式新函数，不动旧的） |

---

## 13. 附录：橡木场景的端到端示例

输入 `perceiver_obs/v0`（截断）：

```json
{"trigger": "new_subgoal",
 "subgoal": {"intent": "obtain", "target": {"kind": "item", "name": "oak_log", "count": 4}},
 "status": {"pos": [10.0, 64.0, 0.0], "dimension": "overworld", "health": 20, "food": 18},
 "inventory": {"oak_log": 1},
 "known_blocks": [
   {"name": "oak_log", "pos": [18, 65, 2], "dist": 8.1, "properties": {"axis": "y"}},
   {"name": "oak_log", "pos": [18, 66, 2], "dist": 8.3, "properties": {"axis": "y"}}
 ],
 "entities": [],
 "scan": {"radius": 32, "scanned": 412,
          "blocks": {"oak_log": {"count": 2, "nearest": [18, 65, 2], "dist": 8.1}}}}
```

输出（Harness 侧 `apply_full_perceive(scene, pois=…, blocks=…, entities=…, recipes=…)` 后）：

```json
{"pois": [{"id": "poi_0", "kind": "resource_cluster", "label": "oak_log_cluster",
           "items": ["oak_log"], "anchor": [18.0, 65.0, 2.0], "dist": 8.3,
           "confidence": 1.0, "source": "perceive_from_api",
           "count": 2, "member_ids": ["b0", "b1"],
           "poi_key": "overworld|oak_log|[18,65,2]"}],
 "candidates": {"blocks": [
     {"id": "b0", "name": "oak_log", "pos": [18, 65, 2], "dist": 8.3, "poi": "poi_0", "properties": {"axis": "y"}, "fails": 0},
     {"id": "b1", "name": "oak_log", "pos": [18, 66, 2], "dist": 8.5, "poi": "poi_0", "properties": {"axis": "y"}, "fails": 0}],
   "entities": [], "recipes": []}}
```

与黄金样例 `scene.oak_tree.json` 的结构差异（预期的、可解释的）：
1. `dist` 按 `pos` 重算（`8.31→8.3`、`8.49→8.5`），样例则是手写的 `8.1/8.3` → **对拍测试只比结构，不比浮点 `dist`**（两种算法下 `b0/b1` 排序一致：8.3 < 8.5）。
2. 样例 `recipes` 是示意内容；真实输出来自 `recipes.json` + 当前背包一步判定。
3. 多出 `count` / `member_ids` / `poi_key` / `fails`——均为 POI/candidate 内部可选字段，不破 schema。
</content>
