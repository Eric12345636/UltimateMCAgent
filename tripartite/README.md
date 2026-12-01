# Tripartite — 三人协作包（Planner / Perceiver / Actor）

**CONTRACT_VERSION：`1.0.0`**

面向 Minecraft Agent **Model 赛道**的三专家接口与共用校验层。  
三人各认领一个模型，**只通过本包约定的 JSON 契约对齐**；不依赖 CoE。

| 角色 | 手册 | 输入 | 输出 | 算力（保底 1×W7900D） |
|---|---|---|---|---|
| **Planner** | [roles/PLANNER.md](roles/PLANNER.md) | Progress + Report | 一条 `subgoal/v1` | 先规则；模型分时 |
| **Perceiver** | [roles/PERCEIVER.md](roles/PERCEIVER.md) | 脏观测 + trigger | `scene/v1` 结构部分 | 先规则；默认不占卡 |
| **Actor** | [roles/ACTOR.md](roles/ACTOR.md) | Subgoal + Scene + recent | API JSON（方案 A） | **优先占卡训练** |

人员填表：[docs/OWNERS.md](docs/OWNERS.md)  
协作流程：[docs/COLLAB.md](docs/COLLAB.md)  
完整字段：[docs/INTERFACES.md](docs/INTERFACES.md)

---

## 5 分钟对齐

1. 三人各自打开自己的 `roles/*.md`，填上名字到 `docs/OWNERS.md`。
2. 在仓库根目录（本包的上一级）执行：

```bash
python -m unittest discover -s tripartite/tests -v
python tripartite/examples/validate_fixtures.py
```

3. 一起看一遍 `examples/fixtures/` 里的黄金 JSON——这就是你们要对齐的「对话语言」。
4. 联调顺序：规则 Planner → 规则 Perceiver → Actor（可先假 Scene）→ 短任务轨迹 → 再各自训练。

**要求：** Python 3.10+，本包 **零第三方依赖**（校验/切分/单测均可本地跑）。模型训练在各自 GPU/AIA 环境进行。

---

## 数据流

```text
                 ┌────────────┐
                 │  Planner   │
                 └─────┬──────┘
           Subgoal (1) │
                       ▼
┌──────────┐     ┌──────────┐     ┌─────────┐
│Perceiver │────▶│ Harness  │◀────│  Actor  │
└──────────┘     └────┬─────┘     └─────────┘
   Scene              │  API 执行
                      ▼
                 Minecraft API
                      │
              Report + Progress
                      └──▶ Planner（下一轮）
```

---

## 目录

```text
tripartite/
  README.md                 ← 你在这里（分享入口）
  docs/
    INTERFACES.md           契约正文 + 脏刷新表
    COLLAB.md               改契约流程、周会对齐
    OWNERS.md               三人登记表
  roles/
    PLANNER.md / PERCEIVER.md / ACTOR.md
  schemas/                  JSON Schema v1
  examples/
    fixtures/               黄金样例（对齐用）
    validate_fixtures.py
  *.py                      共用校验 / 轨迹 / 训练切分 / 评估
  tests/
```

---

## 常用命令

```bash
# 契约回归
python -m unittest discover -s tripartite/tests -v
python tripartite/examples/validate_fixtures.py

# 轨迹 → 三角色训练集（按完整 episode 划分）
python -m tripartite.train_split --traces "runs/*/trajectory.jsonl" --out tripartite/sft_data

# 只切某一角色
python -m tripartite.train_split --traces "runs/*/trajectory.jsonl" --out tripartite/sft_data --roles actor

# 离线评估 / 在线任务模板
python -m tripartite.evaluate --role actor --data tripartite/sft_data/actor/valid.jsonl \
  --base-url http://127.0.0.1:8000/v1 --model your-actor
python -m tripartite.evaluate --role online-template
```

---

## 改接口时

1. 先三人同意 → 改 `docs/INTERFACES.md` + `schemas/` + 校验代码 + `examples/fixtures/`  
2. 测试全绿 → **bump `CONTRACT_VERSION`**（本 README + `docs/OWNERS.md`）  
3. 各角色检查自己的 `roles/*.md` 是否要改验收项  

细节见 [docs/COLLAB.md](docs/COLLAB.md)。

---

## 分享方式

把整个 **`tripartite/`** 目录发给队友（或放进共同仓库）。  
他们不需要 Minecraft 服也能先对齐契约；有测试服后再串 Harness 采轨迹。
