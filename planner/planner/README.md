# Planner（规则 v0 + Qwen 可训练）

契约：`CONTRACT_VERSION 1.0.0`（只读使用 `tripartite/`，不改接口）。

```text
输入：progress/v1 + subgoal_report/v1
输出：恰好一条 subgoal/v1
```

不消费全量 Scene；与 Perceiver 的对接点是：

1. `structure.label` 闭集（`planner/labels.py` ↔ `perceiver.rules`）
2. Harness 在 `new_subgoal` 时触发 Perceiver（见 `planner/harness/miniloop.py`）

默认基座：**Qwen2.5-3B-Instruct**（可用 7B）。

---

## 目录

```text
planner/
  rule_planner.py     规则依赖图引擎
  model.py            rules / Qwen 统一推理入口
  labels.py           structure.label 词表
  deps/iron_tools.json
  train/
    synth_data.py     合成 SFT jsonl
    train_lora.py     Qwen LoRA
    requirements-train.txt
  harness/miniloop.py 离线 Planner→Perceiver
  tests/
  outputs/
```

---

## 5 分钟（规则，无需 GPU）

在仓库根目录 `ai agent for minecraft/`：

```bash
# 用 Local Python（不要用 msys 的 python）
py -3.14 -m unittest discover -s planner/tests -v
py -3.14 -m planner plan
py -3.14 -m planner miniloop --snapshot perceiver/outputs/snapshot.json
py -3.14 -m planner synth --episodes 64 --out planner/sft_data
```

黄金路径核对（工作台完成后不应再要工作台）：

```bash
py -3.14 -c "from planner.rule_planner import *; import json; from pathlib import Path
g=load_dep_graph(); p=json.loads(Path('tripartite/examples/fixtures/progress.after_table.json').read_text(encoding='utf-8'))
r=json.loads(Path('tripartite/examples/fixtures/report.done.json').read_text(encoding='utf-8'))
p=update_progress(p,r,graph=g,inventory_key=p['inventory_key']); print(plan_next_subgoal(p,r,graph=g)['target'])"
```

---

## Qwen 训练（需 CUDA + Python 3.10–3.12）

本机若只有 Python 3.14，请另建 3.11/3.12 环境再训：

```bash
pip install -r planner/train/requirements-train.txt

python -m planner.train.synth_data --episodes 128 --out planner/sft_data

python -m planner.train.train_lora \
  --model Qwen/Qwen2.5-3B-Instruct \
  --data planner/sft_data/train.jsonl \
  --eval planner/sft_data/valid.jsonl \
  --out planner/outputs/qwen25-3b-planner-lora
```

推理：把 adapter 挂到 vLLM / Ollama / transformers，然后：

```bash
python -m planner miniloop --backend qwen \
  --base-url http://127.0.0.1:8000/v1 \
  --model Qwen/Qwen2.5-3B-Instruct

python -m tripartite.evaluate --role planner \
  --data planner/sft_data/valid.jsonl \
  --base-url http://127.0.0.1:8000/v1 \
  --model Qwen/Qwen2.5-3B-Instruct
```

`QwenBackend` 默认 **校验失败回退规则引擎**，联调更稳。

---

## 与 Perceiver 的数据流

```text
Planner --subgoal/v1--> Harness --new_subgoal--> Perceiver --scene/v1--> Actor
                ^                                       |
                +------- report + progress -------------+
```

`miniloop` 用 `perceiver.perceive_offline(snapshot)` 模拟 Harness 在下发 Subgoal 后的一次全量感知，并检查 `structure.label` 是否在词表内。
