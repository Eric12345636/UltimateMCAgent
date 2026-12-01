# Actor — 本地推理壳（Qwen2.5-7B / Ollama）

对接合约：`tripartite` `CONTRACT_VERSION 1.0.0` 方案 A。

```text
输入：subgoal + scene + recent
输出：{"reason","action","args"}  → validate_actor_action
```

## 前置

- 本机已装 Ollama，且拉过模型：
  - `qwen2.5:7b`（默认基座）
  - 或 `qwen2.5-mc:7b`（本机已有 MC 微调名）
- Ollama 默认口：`http://127.0.0.1:11434/v1`

```bash
ollama list
ollama serve   # 若服务未起
```

## 黄金 fixtures 验收（第一步第 3 件事）

在仓库根目录：

```bash
python -m actor --fixtures
# 或指定 MC 微调名
python -m actor --fixtures --model qwen2.5-mc:7b
```

期望：`decision` 通过契约；`pos` 落在 `scene.candidates.blocks`（例如挖橡木）。

## 任意 JSON

```bash
python -m actor \
  --subgoal tripartite/examples/fixtures/subgoal.obtain_table.json \
  --scene tripartite/examples/fixtures/scene.oak_tree.json
```

## 最小采数（无正式 Harness）

规则 Planner + 规则 Perceiver + 规则教师 Actor。

```bash
# 工作台链
python -m actor.collect --task table --episodes 20 --backend mock --out-dir runs/actor_min

# 挖矿 / 下矿 / 地底探索
python -m actor.collect --task mine --episodes 25 --backend mock --out-dir runs/actor_mine

# 木→石→铁镐→铁工具/防具→钻石
python -m actor.collect --task iron --episodes 10 --backend mock --out-dir runs/actor_iron

# 真服（需 mc-agent-api ≥1.3.23）。策略见 actor/strategy/：posture 脚下垫高、control 脱困、
# 阶梯下挖、地表遇敌挖三填一；地下夜里继续采矿。死亡掉落开；死 1 次可重开链，死 2 次判负。
# 判定见 actor/live_judgment.py；整理用 runs/organize_iron.py。
# 满包丢废料；冒烟：python runs/smoke_live_api.py
python -m actor.collect --task iron --episodes 2 --backend api --out-dir runs/actor_iron --username Eyjafjalla
python -m actor.collect --task iron --episodes 1 --backend api --out-dir runs/actor_iron --username Eyjafjalla --no-reset --max-steps 600

# 整理原始局：成功→actor_iron_clean，失败/中断→actor_iron/_rejected
python runs/organize_iron.py

# 清理后的训练集：只收成功局，丢掉溺水/跳搭/待命等废步与连续刷屏
python -m tripartite.train_split --traces "runs/actor_iron_clean/*.jsonl" --out tripartite/sft_data/actor_iron --roles actor

# 整条线（铁器+钻+岩浆桶+黑曜石+浇地狱门）
python -m actor.collect --task story --episodes 40 --backend mock --out-dir runs/actor_story --max-steps 2000
python runs/organize_story.py
python -m tripartite.train_split --traces "runs/actor_story_clean/*.jsonl" --out tripartite/sft_data/actor_story --roles actor
```

## 铁器 / Story 状态

- **mock iron**：`wood → stone_pickaxe → 铁镐 → 铁剑/靴/盔 → 钻石`。
- **mock story**：iron 线之后继续 `岩浆桶 → 浇黑曜石 → 浇门框 → 打火石点火`（`lit_nether_portal`）。
- `train_split` 默认 `success_only`：失败局不进集；Actor 侧滤掉溺水/跳搭/status 与连续同决策。

## W7900D 训练

本机只采数 + `--check-only`。14B LoRA 上卡流程（打包、Console、开训、serve）见：

**[`_upload_w7900d/README.md`](../_upload_w7900d/README.md)**

## 代码入口

- `actor.infer.build_messages` / `decide` — 本机 Qwen7B 推理壳
- `actor.collect` — 最小采数环
- `actor.rules_*` / `mock_world` — 规则 P/V/A + 离线世界
