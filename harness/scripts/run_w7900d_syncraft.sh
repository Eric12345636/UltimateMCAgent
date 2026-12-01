#!/usr/bin/env bash
# W7900D：假定本机已起 mc-agent-api → syncraft.ericzh.xyz
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

CFG="${1:-harness/examples/competition.w7900d.syncraft.json}"
export PYTHONPATH="$ROOT:$ROOT/planner${PYTHONPATH:+:$PYTHONPATH}"

export MC_AGENT_USER="${MC_AGENT_USER:-Eyjafjalla}"
if [[ -z "${MC_AGENT_PASSWORD:-}" && -z "${MC_AGENT_TOKEN:-}" ]]; then
  # 尝试从同目录 mc-agent-api/config.json 读 offline password（卡机本地文件）
  if [[ -f mc-agent-api/config.json ]]; then
    export MC_AGENT_PASSWORD="$(python3 - <<'PY'
import json
print(json.load(open("mc-agent-api/config.json",encoding="utf-8")).get("auth",{}).get("password") or "")
PY
)"
  fi
fi
if [[ -z "${MC_AGENT_PASSWORD:-}" && -z "${MC_AGENT_TOKEN:-}" ]]; then
  echo "请 export MC_AGENT_PASSWORD=...（与 mc-agent-api offline password 一致）"
  exit 1
fi

echo "[info] probing api..."
if ! curl -fsS -m 3 -o /dev/null -w "%{http_code}" \
  -H "Authorization: Bearer x" \
  http://127.0.0.1:18900/api/v1/status 2>/dev/null | grep -Eq '401|200|403'; then
  # status without token may 401; connection refused is fatal
  if ! curl -fsS -m 2 -o /dev/null http://127.0.0.1:18900/ 2>/dev/null; then
    echo "[fatal] 127.0.0.1:18900 无响应。请先 tmux 起 mc-agent-api（见 harness/docs/W7900D_SYNCRAFT.md）"
    exit 1
  fi
fi

mkdir -p runs/harness_w7900d
exec python3 -m harness "$CFG" --allow-any-gamemode
