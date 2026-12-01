#!/usr/bin/env bash
# 在 W7900D 容器内、仓库根（含 harness/ actor/ …）执行
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

CFG="${1:-harness/examples/competition.w7900d.localtest.json}"
export PYTHONPATH="$ROOT:$ROOT/planner${PYTHONPATH:+:$PYTHONPATH}"

if [[ -z "${MC_AGENT_USER:-}" ]]; then
  echo "请先: export MC_AGENT_USER='角色名'"
  exit 1
fi
if [[ -z "${MC_AGENT_PASSWORD:-}" && -z "${MC_AGENT_TOKEN:-}" ]]; then
  echo "请先: export MC_AGENT_PASSWORD='...'  或  MC_AGENT_TOKEN"
  exit 1
fi

# 可选：确认 Actor 推理口（rules 策略可跳过）
if curl -fsS -m 2 http://127.0.0.1:8000/v1/models >/dev/null 2>&1; then
  echo "[ok] serve_lora 可达 :8000"
else
  echo "[warn] 127.0.0.1:8000 无响应 — 当前若 model.policy=rules 仍可跑"
fi

# syncraft 同机部署时 api 就是 127.0.0.1:18900；见 run_w7900d_syncraft.sh
API="$(python3 - <<PY
import json
print(json.load(open("$CFG",encoding="utf-8")).get("api",""))
PY
)"
echo "[info] api=$API"
if [[ "$API" == *REPLACE* ]]; then
  echo "[fatal] 请先填写配置里的 api"
  exit 1
fi

mkdir -p runs/harness_w7900d
exec python3 -m harness "$CFG" --allow-any-gamemode
