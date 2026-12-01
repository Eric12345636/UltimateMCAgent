# 正式赛接入流程（W7900D）

## 已定参数

| 项 | 值 |
|---|---|
| 正式 Bot | `Eyjafjalla` |
| 密码 | 皮肤站密码（只放环境变量） |
| HTTP API（文档示例） | `https://mc-api.windywindie.top/api/v1` |
| 闸门 | `ready: true` **且** `gamemode: survival` |
| 时长 | 默认 8h（`durationSeconds: 28800`） |
| Actor | 默认 `rules`；有 LoRA 时可改 `model` + `127.0.0.1:8000` |

若裁判另有新地址，只改配置里的 `api`。

代码分支：`https://github.com/laisweet/UltimateMCAgent` → `harness-syncraft-w7900d`

---

## 0. 进 Console / 更新代码

若尚未克隆：

```bash
sudo -i
cd ~
git clone -b harness-syncraft-w7900d --depth 1 \
  https://gitclone.com/github.com/laisweet/UltimateMCAgent.git mc-agent
cd ~/mc-agent
```

若已有目录：

```bash
cd ~/mc-agent
git fetch origin
git checkout harness-syncraft-w7900d
git pull --ff-only
```

---

## 1. 先探测正式 API（必做）

```bash
cd ~/mc-agent
export MC_AGENT_USER='Eyjafjalla'
export MC_AGENT_PASSWORD='你的皮肤站密码'

python3 - <<'PY'
import json, os, urllib.request
API = 'https://mc-api.windywindie.top/api/v1'
user = os.environ['MC_AGENT_USER']
pw = os.environ['MC_AGENT_PASSWORD']
body = json.dumps({'username': user, 'password': pw}).encode()
req = urllib.request.Request(
    API + '/auth/login', data=body,
    headers={'Content-Type': 'application/json', 'Accept': 'application/json'},
    method='POST',
)
with urllib.request.urlopen(req, timeout=60) as resp:
    data = json.loads(resp.read().decode())
tok = data.get('token') or (data.get('result') or {}).get('token')
assert tok, data
print('login_ok')
req2 = urllib.request.Request(
    API + '/status',
    headers={'Authorization': 'Bearer ' + tok, 'Accept': 'application/json'},
    method='GET',
)
with urllib.request.urlopen(req2, timeout=60) as resp:
    st = json.loads(resp.read().decode())
res = st.get('result') or st
print(json.dumps({
  'ready': res.get('ready'),
  'gamemode': res.get('gamemode') or res.get('gameMode'),
  'alive': res.get('alive'),
  'username': res.get('username'),
  'pos': res.get('pos'),
  'dimension': res.get('dimension'),
}, ensure_ascii=False, indent=2))
PY
```

期望：打印 `login_ok`，并看到 `ready` / `gamemode`。

| 结果 | 含义 |
|---|---|
| `login_ok` 且 `gamemode=survival` 且 `ready=true` | 可立刻开跑 |
| `login_ok` 但 `ready=false` / 非 survival | 等裁判切模式；开跑后 Harness 会轮询等待 |
| `no_profile` | 应用角色名 `Eyjafjalla`，不要用邮箱 |
| `invalid_credentials` | 密码/角色不对 |
| 超时 / Cloudflare / 连接失败 | 卡机出网或 API 地址有变；核对裁判最新 URL |

探测成功后**建议登出**（可选）：同一脚本里若有 token，可再 `POST /auth/logout`。

---

## 2. 写正式赛配置

```bash
cd ~/mc-agent
cp harness/examples/competition.formal.example.json my_formal.json
# 默认 api 已是 https://mc-api.windywindie.top/api/v1
# 若裁判给了别的地址：
# nano my_formal.json
```

确认：

```bash
python3 -m harness my_formal.json --dry-config
```

应看到 `"username": "Eyjafjalla"`、`"api": "https://mc-api.windywindie.top/api/v1"`。

---

## 3. 开跑（正式闸门，无 allow-any-gamemode）

**不要**再开本地 syncraft 的 `mc-api` tmux（正式赛直连裁判 HTTPS）。

```bash
cd ~/mc-agent
tmux new -s harness-formal
```

tmux 内：

```bash
cd ~/mc-agent
export PYTHONPATH="$HOME/mc-agent:$HOME/mc-agent/planner"
export MC_AGENT_USER='Eyjafjalla'
export MC_AGENT_PASSWORD='你的皮肤站密码'
python3 -m harness my_formal.json
```

Harness 会：`auth/login` → 等到 `ready` **且** `survival` → Planner/Perceiver/Actor 循环 → 到点读 advancements 粗算分 → logout。

正常后：`Ctrl+B`，再 `D`。

---

## 4. 验收

```bash
tmux ls
ls -lt ~/mc-agent/runs/harness_formal/
tmux attach -t harness-formal   # 看 login_ok / ready / step
```

---

## 5. 停止

```bash
tmux attach -t harness-formal
# Ctrl+C
tmux kill-session -t harness-formal
```

---

## 与测试服差异

| | syncraft 测试 | 正式赛 |
|---|---|---|
| API | 卡机自建 `127.0.0.1:18900` | `https://mc-api.windywindie.top/api/v1` |
| 密码 | offline `config.json` | 皮肤站密码 |
| 旗标 | `--allow-any-gamemode` | **不加** |
| 自建 mc-agent-api | 要 | **不要** |
