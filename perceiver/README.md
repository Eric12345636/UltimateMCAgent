# Perceiver（规则实现 v0.1）

把散乱的公开 API 观测收成 **结构级 Scene**：`pois` + `candidates` + `threat`（`scene/v1` 的结构部分）。
纯 Python + 标准库，零第三方依赖；**不改 `tripartite/` 任何文件**（只读调用它的校验与写回工具）。

```bash
python -m perceiver --radius 32                        # 连本地 API，全扫一次，写 scene JSON
python -m perceiver --offline perceiver/outputs/snapshot.json   # 离线回放（不需要服务器）
python -m perceiver --watch 30 --verbose               # 每 30s 重扫
```

实测（本地 API，半径 32，森林场景）：**≈40 次调用 / ≈4 s 网络 + 3.5 s 客户端扫描**，纯算法构建 **33 ms**。

---

## 1. 目录

```text
perceiver/
  mcapi.py      API 客户端（urllib，同步；统一 ApiError 携带 error.code）
  scan.py       观测采集 + 归一化（summary/list 两种 payload、id→entity_id、dist 重算）
  cluster.py    按方块族的 union-find 连通聚类
  rules.py      全部可调规则：族表 / 链接半径 / label 词表 / 评分 / 上限 / 配方 / 威胁阈值
  builder.py    纯算法核心：blocks → pois + candidates + threat（无 IO、确定性）
  threat.py     威胁分档（只吃 hostile）
  recipes.py    一步式配方可行性候选
  assembly.py   用 tripartite 的 empty_scene/patch_scene/apply_full_perceive 组装 scene/v1
  runner.py     会话与编排（live / offline）
  __main__.py   CLI
  tests/        52 个单测（纯算法，不需要服务器）+ 可选真机冒烟
  outputs/      scene_*.json、snapshot.json（离线回放夹具）
```

凭据与地址：`MC_API_BASE`（默认 `http://127.0.0.1:18900/api/v1/`）、`MC_USER`、`MC_PASS`；
未设置时从仓库根 `requests.py` 的 `LOGIN_DATA` 解析（解析文本，不 import，避免遮蔽 PyPI `requests`）。

---

## 2. 实测 API 行为（决定实现形态，都是本机跑出来的）

| 观察 | 结论 | 代码里的应对 |
|---|---|---|
| 单类型 `find_blocks` | **精确**，`limit` 无上限，结果**按 dist 升序**，多次调用完全一致 | 逐类型扫描 |
| 2 类型合并调用 | 仍精确 | 保留可能性，但实现坚持单类型（见下一行） |
| **3 个及以上类型** | 静默截断（约 1.9k 行，且与 radius 无关） | **禁止批量**，一次只查一个类型 |
| 摘要模式（不传 types） | `result.blocks` 是 **dict**（名字→count/nearest/dist）；`scanned` 上限 **4000** | `discover_radius=24`（≤24 才是完整普查），否则只当"有哪些类型"的提示 |
| 并发请求 | 12 线程与顺序耗时一致（3.3s vs 3.7s） | 同步实现，不引入线程 |
| `water` 单类型 | 10000 行**硬上限** | 大水体只拿最近 1 万个块，够用 |
| `get_entities` | 字段是 `id` 不是 `entity_id`；敌对生物也**不带 health** | 归一化层改名；威胁规则不依赖 health |
| 观察接口 | 不占动作锁 | 可在任何时候扫，但全量感知仍放在动作边界 |

> 结论：**"全扫" = 1 次摘要普查枚举类型 + 每个类型 1 次精确查询**。这既绕开了 3+ 类型截断，也避免为
> 树叶/花草这类不进 Scene 的方块浪费调用（实测 radius 32 时 47 个类型里只有 32 个值得查）。

---

## 3. 算法

```text
status/inventory ─┐
摘要普查 (r=24) ──┤ 类型枚举
                  ├─▶ 逐类型精确查询 (r=32, limit 无上限) ──▶ 归一化 ──▶ 聚类 ──▶ POI 评分/截断
allowlist ────────┘                                                            │
get_entities ─────────────────────────────────────────────▶ 威胁分档           ▼
inventory ────────────────────────────────────────────────▶ 配方候选 ──▶ candidates（回填 poi 反链）
```

1. **采集**（`scan.py`）：摘要普查 → 只对 POI 家族类型做精确查询 → 追加 `allowlist`（矿/站点/作物/液体/工具，
   按维度裁剪：下界专属矿不在主世界查）→ `get_entities`。
2. **归一化**：`pos` 转 float；`dist` **按当前 `self.pos` 重算**（合并/移动后旧距离会失效）；`(name, pos)` 去重；
   `id → entity_id`；摘要 dict 与列表两种 payload 分开处理。
3. **聚类**（`cluster.py`）：按方块名分组，按族做 union-find 连通分量（网格索引，O(n)）：
   原木 `xz≤1, |dy|≤3`（树干竖列）、矿/石/水 `xz≤2, |dy|≤2`、地面 `xz≤3`、作物 `xz≤4`。
4. **POI**：一个分量 → 一个 POI。
   - `label` 词表（Perceiver 自定）：`<block>_cluster`（木/石/地面）、`ore_vein`、`water_source`、
     `<block>_patch`（作物）、`<block>`（站点/床/工具/熔岩）。
   - `anchor` = 组内 **dist 最小的成员坐标**（不是质心——质心会落在空气里，Actor 拿去 `dig` 必失败）。
   - `dist = min(member.dist)`、`count` = 真实成员数、`source="perceive_from_api"`、`poi_key` 稳定键。
   - 软地面（草/土/雪…）与树叶/花草**不进 POI**；`ground`≥3、`stone`≥2 才有资格。
5. **选 POI**：`score = dist - family_bonus`，`station 34 / bed 34 / crop 15 / ore 10 / log 8 / stone 4 /
   fluid 2 / utility 3 / ground 0`；每族有上限（如 log≤3、ore≤3、fluid≤1）保证多样性，不足名额按分数回填；
   默认 `cap_pois=12`。实测效果：森林里 3 棵树 + 水 + 3 处矿脉 + 石堆 + 工作台 + 火把 + 圆石 + 沙砾。
6. **candidates**：先放**每个 POI 的 anchor**（保证 POI 不悬空），再按 POI **轮流**取最近成员
   （`cap_blocks=96`、`cap_per_poi=24`），最后按距离排序编号 `b0..`，每个块带 `poi` 反链。
7. **threat**（`threat.py`）：只吃 `type=="hostile"` + `/status.nearest_hostile` 兜底（0 次额外调用）。
   3 格危险、8 格警戒、爆炸物 12 格警戒；**动物不算威胁**（共用层 `_threat_from_entities` 会把牛判成 danger，
   所以 scene 的 threat 由本包覆盖，不改共用层）。
8. **recipes**：对当前背包做**一步**可行性判定（不递归），与黄金样例语义一致：
   `oak_log:1` → `oak_planks` 可行、`crafting_table` 缺 `oak_planks`。

---

## 4. 输出示例（真实运行，节选）

```jsonc
"pois": [
  {"id": "poi_0", "kind": "resource_cluster", "label": "oak_log_cluster", "items": ["oak_log"],
   "anchor": [-16, 64, 3], "dist": 5.7, "count": 5, "confidence": 1.0,
   "source": "perceive_from_api", "member_ids": ["b28","b31","b32","b33","b38"],
   "poi_key": "overworld|oak_log|-16,64,3"},
  {"id": "poi_8", "kind": "station", "label": "crafting_table", "items": ["crafting_table"],
   "anchor": [33, 72, 12], "dist": 44.8, "count": 1, ...}
],
"candidates": {
  "blocks": [{"id": "b0", "name": "oak_log", "pos": [-16, 63, 3], "dist": 5.9,
              "poi": "poi_0", "properties": {"axis": "y"}}],
  "entities": [{"entity_id": 157089, "name": "bee", "type": "animal",
                "pos": [-16.8, 63.8, -2.1], "dist": 8.7}],
  "recipes": [{"id": "r0", "item": "oak_planks", "needs": {"oak_log": 1}, "feasible": false,
               "missing": ["oak_log"]}]
},
"threat": {"level": "safe", "nearest": null}
```

完整样例：`perceiver/outputs/scene_*.json`（每次运行写一份）；`snapshot.json` 是 radius 64 的真实全量快照，
可 `--offline` 回放。

---

## 5. 调参

全部集中在 `perceiver/rules.py`：

| 表 | 作用 |
|---|---|
| `STATIONS / CROPS / STONE_LIKE / GROUND / SOFT_GROUND / ORE_NAMES / PLANTS / HAZARDS / UTILITY` | 方块名 → 家族 |
| `LINK_RADIUS` | 每族聚类的水平/垂直链接半径 |
| `POI_LABELS / poi_label() / poi_kind()` | label 词表与 kind |
| `FAMILY_BONUS / FAMILY_MAX_POIS / FAMILY_MIN_COUNT` | POI 评分、多样性上限、最小规模 |
| `ALLOWLIST / allowlist_for(dim)` | 摘要漏掉的稀有类型（矿/站点/作物/液体/工具） |
| `RECIPES` | 配方候选表 |
| `RADIUS_DANGER / RADIUS_WARN / EXPLOSIVE / DANGEROUS` | 威胁分档 |

`perceiver/config.py` 管 `Settings`：`radius`、`discover_radius`、`include_allowlist`、`cap_pois`、
`cap_blocks`、`cap_per_poi`、`cap_entities`、`cap_recipes`、超时/重试。

---

## 6. 测试

```bash
python -m unittest discover -s perceiver/tests -t .          # 52 tests，0 依赖、不联网
MC_LIVE=1 python -m unittest perceiver.tests.test_live -v    # 真机冒烟（登录 + 全扫 + validate_scene）
python -m unittest tripartite.tests.test_scene_progress tripartite.tests.test_subgoal tripartite.tests.test_fixtures
```

覆盖点：聚类连通性/确定性、软地面过滤、最小规模、POI anchor 落在成员坐标、`poi` 反链完整、cap 生效
（且 anchor 不被 cap 挤掉）、ID 跨轮次稳定、空观测仍产出合法 Scene、威胁不吃动物/兜底 `/status`、
配方与黄金样例同语义、两种 `find_blocks` payload 归一化、离线回放、`validate_scene` 全绿，
以及**每个 candidate 都能通过 Actor 的 grounding 校验**（`validate_actor_action`）。

---

## 7. 已知限制 / 下一步

| # | 限制 | 说明 |
|---|---|---|
| 1 | **无目标条件化** | 按本阶段要求固定半径全扫；远处目标不进 Scene。第二阶段可按 Subgoal 的 `intent/target` 决定类型与半径（见 `DESIGN.md` §5.1） |
| 2 | 软地面/植物不进 candidates | 草/土/树叶/花草不占候选位；若 Actor 需要挖土，需第二阶段按目标补扫 |
| 3 | `water` 10000 行上限 | 超大水体只拿最近的 1 万个块 |
| 4 | 未接 Harness 主循环 | 本包产出独立 `scene/v1`；接 Harness 时应由 Harness 调 `build_scene_update` + `apply_full_perceive`，且 `self`/`inventory` 由 Harness patch（`assembly.py` 里的 patch 只是为了让 CLI 能独立跑） |
| 5 | 共用层 `freshness.stale` 缺陷 | 本实现每轮都写 `stale=false`；接入 Harness 时需按 `DESIGN.md` §2.2 D1 处理（本包不修改共用层） |
| 6 | `requests.py` 影子模块 | 新代码不依赖它；它的问题（硬编码凭据、吞异常、GET 带 body）保持原样，由其作者决定是否删除 |

`DESIGN.md` 是设计阶段方案，其中"目标条件化查询"按本阶段要求未实现，其余（POI 结构、anchor 规则、
稳定 ID、候选截断、威胁规则、指标）已落地。
