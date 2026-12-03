# W7900D 合作者上手指南（逐步、不跳步）

面向：**从未接触过本仓库** 的合作者。  
目标：在 AIA **W7900D** 容器里跑通 Tripartite Harness（Planner + Perceiver + Actor），连上测试服或正式赛 API。

读完并做完本文后，你应能看到日志里的 `login_ok` → `ready` → `step`。

---

## 0. 开始前你需要向队友拿到这些

向仓库维护者索取（**不要**发到公开群、不要提交进 Git）：

| 项目 | 说明 | 示例形态 |
|---|---|---|
| Git 分支 | 含 harness 的分支名 | `harness-syncraft-w7900d` |
| Git 仓库 | 可 clone 的 fork | `https://github.com/laisweet/UltimateMCAgent` |
| **测试服** offline 密码 | 仅 syncraft 自建 API 用 | 一串十六进制/口令 |
| **正式赛** 皮肤站密码 | 正式 Bot 登录用 | 队友提供 |
| 正式 Bot 角色名 | 已定为 | `Eyjafjalla` |
| 正式 API | 文档默认 | `https://mc-api.windywindie.top/api/v1`（若裁判更新以裁判为准） |

你还需要：

- AIA / Incus 控制台账号，能打开 **W7900D** 实例的 **终端（Console）**
- 能在 Console 里执行命令（建议有 `sudo`）

**两条互斥路径（先选一条）：**

| 路径 | 何时用 | API 在哪 |
|---|---|---|
| **A. 测试服 syncraft** | 联调、熟悉流程 | 卡机上自建 `mc-agent-api` → 游戏服 `syncraft.ericzh.xyz` |
| **B. 正式赛** | 开赛 / 正式复测 | 直连裁判 HTTPS API，**不**自建本地 API |

下文先写公共步骤，再分路径 A / B。

---

## 1. 打开 W7900D 终端

1. 浏览器登录 AIA / Incus 面板。  
2. 打开实例 **W7900D**。  
3. 点击右侧 **「终端」/ Console**。  
4. 出现 Linux 提示符后执行：

```bash
whoami
pwd
df -h ~
```

若不是 root 且后续装软件失败，再执行：

```bash
sudo -i
whoami
```

---

## 2. 检查基础工具

```bash
command -v git || echo 'NO_GIT'
command -v python3 || echo 'NO_PYTHON3'
command -v curl || echo 'NO_CURL'
command -v tmux || echo 'NO_TMUX'
command -v node || echo 'NO_NODE'
command -v npm || echo 'NO_NPM'
```

### 2.1 缺 git / curl / tmux（apt，不走 GitHub）

```bash
sudo apt-get update
sudo apt-get install -y git curl tmux ca-certificates
hash -r
git --version
curl --version | head -1
tmux -V
```

### 2.2 缺 Node / npm，或 `node -v` 低于 v18

先试 apt：

```bash
sudo apt-get update
sudo apt-get install -y nodejs npm
hash -r
node -v
npm -v
```

若仍是 v12 等过旧版本，装 Node 20（npmmirror，不依赖 GitHub）：

```bash
cd /tmp
curl -fsSL -o node-v20.18.1-linux-x64.tar.xz \
  https://npmmirror.com/mirrors/node/v20.18.1/node-v20.18.1-linux-x64.tar.xz
sudo mkdir -p /usr/local/lib/nodejs
sudo tar -xJf node-v20.18.1-linux-x64.tar.xz -C /usr/local/lib/nodejs
sudo ln -sf /usr/local/lib/nodejs/node-v20.18.1-linux-x64/bin/node /usr/local/bin/node
sudo ln -sf /usr/local/lib/nodejs/node-v20.18.1-linux-x64/bin/npm /usr/local/bin/npm
sudo ln -sf /usr/local/lib/nodejs/node-v20.18.1-linux-x64/bin/npx /usr/local/bin/npx
hash -r
node -v
npm -v
```

期望：`node -v` 显示 **v18+**（推荐 v20）。

---

## 3. 克隆代码（优先镜像）

```bash
cd ~
# 若已有旧目录且不确定，先改名备份：
# mv mc-agent mc-agent.bak.$(date +%s)

git clone -b harness-syncraft-w7900d --depth 1 \
  https://gitclone.com/github.com/laisweet/UltimateMCAgent.git mc-agent

cd ~/mc-agent
ls harness actor planner perceiver tripartite RULES.md mc-agent-api
```

若超时，依次试备用镜像：

```bash
cd ~
rm -rf mc-agent
git clone -b harness-syncraft-w7900d --depth 1 \
  https://ghfast.top/https://github.com/laisweet/UltimateMCAgent.git mc-agent
```

或：

```bash
cd ~
rm -rf mc-agent
git clone -b harness-syncraft-w7900d --depth 1 \
  https://gh-proxy.com/https://github.com/laisweet/UltimateMCAgent.git mc-agent
```

核对关键文件：

```bash
cd ~/mc-agent
test -f harness/docs/W7900D_COLLABORATOR_GUIDE.md && echo 'guide_ok'
test -f harness/examples/competition.w7900d.syncraft.json && echo 'syncraft_cfg_ok'
test -f harness/examples/competition.formal.example.json && echo 'formal_cfg_ok'
test -f mc-agent-api/config.syncraft.example.json && echo 'api_cfg_ok'
```

更新已有克隆：

```bash
cd ~/mc-agent
git fetch origin
git checkout harness-syncraft-w7900d
git pull --ff-only
```

---

# 路径 A — 测试服 syncraft（自建 API）

适合：第一次跑通、不连正式赛。

## A4. 安装 mc-agent-api 依赖

```bash
cd ~/mc-agent/mc-agent-api
npm install --registry=https://registry.npmmirror.com
ls node_modules | head
```

## A5. 写本地 config.json（含密码，勿外传）

```bash
cd ~/mc-agent/mc-agent-api
cp config.syncraft.example.json config.json
nano config.json
```

改成（**只改 password**，其余保持）：

```json
{
  "http": {
    "host": "127.0.0.1",
    "port": 18900
  },
  "minecraft": {
    "host": "syncraft.ericzh.xyz",
    "port": 25565,
    "version": "1.21.11"
  },
  "auth": {
    "type": "offline",
    "password": "向队友要的offline密码",
    "allowedUsers": [
      "Eyjafjalla",
      "Agent_1"
    ]
  },
  "readiness": {
    "type": "direct"
  }
}
```

保存：`Ctrl+O` 回车，`Ctrl+X`。

检查：

```bash
cd ~/mc-agent/mc-agent-api
python3 - <<'PY'
import json
c=json.load(open('config.json',encoding='utf-8'))
assert c['minecraft']['host']=='syncraft.ericzh.xyz'
assert c['http']['port']==18900
assert c['auth']['password'] not in ('', 'CHANGE_ME')
print('config OK')
PY
getent hosts syncraft.ericzh.xyz || ping -c 2 syncraft.ericzh.xyz || true
```

## A6. 启动 API（tmux）

```bash
cd ~/mc-agent/mc-agent-api
tmux new -s mc-api
```

**在 tmux 窗口内：**

```bash
cd ~/mc-agent/mc-agent-api
npm start
```

看到监听 `18900` 后：先按 `Ctrl+B`，再按 `D`（脱离，不要 Ctrl+C）。

探活：

```bash
tmux ls
curl -sS -m 5 -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18900/api/v1/status || echo fail
```

不是 `Connection refused` 即可。

## A7. 启动 Harness（测试）

```bash
cd ~/mc-agent
tmux new -s harness-compete
```

**在新 tmux 内再 export 一次**（新会话不继承外面的变量）：

```bash
cd ~/mc-agent
export PYTHONPATH="$HOME/mc-agent:$HOME/mc-agent/planner"
export MC_AGENT_USER=Eyjafjalla
export MC_AGENT_PASSWORD='与config.json里auth.password完全相同'
python3 -m harness harness/examples/competition.w7900d.syncraft.json --allow-any-gamemode
```

期望日志顺序出现：

1. `login_ok`  
2. `ready`  
3. `subgoal`  
4. `step`  

正常后：`Ctrl+B`，再 `D`。

## A8. 测试验收

```bash
tmux ls
ls -lt ~/mc-agent/runs/harness_w7900d/
```

应有会话 `mc-api`、`harness-compete`，且存在 `traj_*.jsonl`。

---

# 路径 B — 正式赛（直连裁判 API）

适合：正式赛 / 正式复测。  
**不要**再开路径 A 的本地 `mc-api`（除非队友另有说明）。

默认 API：`https://mc-api.windywindie.top/api/v1`  
正式 Bot：`Eyjafjalla` + **皮肤站密码**（不是 offline 密码）。

## B4. 探测正式 API 登录与 status

**密码、Header 里禁止出现中文**（否则会 `UnicodeEncodeError: latin-1`）。

```bash
cd ~/mc-agent
export MC_AGENT_USER=Eyjafjalla
export MC_AGENT_PASSWORD='队友提供的皮肤站密码'

python3 - <<'PY'
import json, os, time, urllib.request
API = 'https://mc-api.windywindie.top/api/v1'
user = os.environ['MC_AGENT_USER']
pw = os.environ['MC_AGENT_PASSWORD']
assert user.isascii() and pw.isascii(), 'USER/PASSWORD must be ASCII only'
body = json.dumps({'username': user, 'password': pw}).encode('utf-8')
req = urllib.request.Request(
    API + '/auth/login', data=body, method='POST',
    headers={
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'User-Agent': 'mc-agent-harness/0.1',
    },
)
with urllib.request.urlopen(req, timeout=60) as r:
    data = json.loads(r.read().decode())
tok = data.get('token') or (data.get('result') or {}).get('token')
print('login_ok', bool(tok), 'bot', data.get('bot_username'))
assert tok
for i in range(40):
    req2 = urllib.request.Request(
        API + '/status', method='GET',
        headers={
            'Authorization': 'Bearer ' + tok,
            'Accept': 'application/json',
            'User-Agent': 'mc-agent-harness/0.1',
        },
    )
    with urllib.request.urlopen(req2, timeout=60) as r:
        res = (json.loads(r.read().decode()).get('result') or {})
    print(i, {k: res.get(k) for k in ('ready', 'gamemode', 'alive', 'pos', 'dimension', 'readiness_state')})
    gm = res.get('gamemode') or res.get('gameMode')
    if res.get('ready') and gm == 'survival':
        print('GO')
        break
    time.sleep(3)
else:
    print('STILL_WAITING_ask_teammate_or_judge')
PY
```

| 结果 | 含义 |
|---|---|
| `login_ok` + 最终 `GO` | 可开跑 |
| `login_ok` 但一直 `ready=False` / `gamemode=None` | 账号通了，世界未就绪或未切 survival，等裁判或继续等 |
| `HTTP 403` / Cloudflare | 机房出口 IP 被拒：换网络、代理，或本机跑 Harness，或请裁判放行 IP |
| `invalid_credentials` / `no_profile` | 角色名必须是 `Eyjafjalla`，密码用皮肤站的 |

## B5. 写正式配置并 dry-config

```bash
cd ~/mc-agent
cp harness/examples/competition.formal.example.json my_formal.json
# 若裁判给了新 API，只改 my_formal.json 里的 "api"
python3 -m harness my_formal.json --dry-config
```

应看到 `"username": "Eyjafjalla"` 与正确的 `"api"`。

## B6. 启动正式 Harness

```bash
cd ~/mc-agent
tmux new -s harness-formal
```

tmux 内：

```bash
cd ~/mc-agent
export PYTHONPATH="$HOME/mc-agent:$HOME/mc-agent/planner"
export MC_AGENT_USER=Eyjafjalla
export MC_AGENT_PASSWORD='皮肤站密码'
python3 -m harness my_formal.json
```

**不要**加 `--allow-any-gamemode`。  
Harness 会 login，并等到 `ready==true` 且 `gamemode==survival` 后再行动。

正常后：`Ctrl+B`，再 `D`。

## B7. 正式赛验收

```bash
tmux ls
ls -lt ~/mc-agent/runs/harness_formal/
tmux attach -t harness-formal
```

期望：`login_ok` → `ready` → `subgoal` → `step`。

---

## 5. 日常运维（两条路径通用）

### 看日志

```bash
tmux attach -t harness-compete    # 测试
# 或
tmux attach -t harness-formal     # 正式
# 脱离：Ctrl+B 然后 D
```

```bash
tmux attach -t mc-api             # 仅路径 A
```

### 停止

```bash
tmux kill-session -t harness-compete 2>/dev/null
tmux kill-session -t harness-formal 2>/dev/null
tmux kill-session -t mc-api 2>/dev/null
```

### 拉最新代码

```bash
cd ~/mc-agent
git pull --ff-only
# 路径 A：若 API 依赖有变，再到 mc-agent-api 里 npm install
# 然后按需重启对应 tmux 会话
```

---

## 6. 常见问题速查

| 现象 | 处理 |
|---|---|
| `npm: not found` / Node 过旧 | 回 **第 2 节** |
| `git clone` 超时 | 换 **第 3 节** 镜像 |
| `Connection refused :18900` | 路径 A：API 没起，`tmux attach -t mc-api` |
| `invalid_credentials` | 测服用 offline 密码；正式赛用皮肤站密码；角色名 `Eyjafjalla` |
| `no_profile` | 不要用邮箱登录；用角色名 `Eyjafjalla` |
| `UnicodeEncodeError: latin-1` | Header/环境变量里有中文；密码只保留 ASCII |
| `HTTP 403` 访问正式 API | 出口 IP 被拒；换网络/代理或本机跑；问裁判 |
| `ready=False` 很久 | 正常可能在进服；正式赛需等 survival；超过数分钟问队友/裁判 |
| `ModuleNotFoundError: harness/planner` | 检查 `PYTHONPATH="$HOME/mc-agent:$HOME/mc-agent/planner"` |

---

## 7. 架构一句话（给合作者对齐）

```text
Harness(Python)
  → POST {api}/auth/login（Eyjafjalla）
  → 轮询 GET /status 直到 ready（正式赛还要 survival）
  → Planner 出 subgoal → Perceiver 出 scene → Actor 出动作
  → 调 mc-agent-api 执行 dig/move_to/…
```

- **路径 A**：`{api}=http://127.0.0.1:18900/api/v1`，背后 bot 进 `syncraft.ericzh.xyz`  
- **路径 B**：`{api}=https://mc-api.windywindie.top/api/v1`，裁判托管 bot  

可选：Actor 用 W7900D 上 `serve_lora :8000` 时，把配置里 `model.policy` 改成 `model`（默认 `rules` 不需要 GPU 推理服务）。

---

## 8. 安全约定

1. `config.json`、皮肤站密码、token **禁止** `git add` / 发 Issue / 发公开群。  
2. 对话或截图里出现过的 token 视为泄露，重新 login 换新 token，旧的作废。  
3. 仓库里只有 `*.example.json`；真密码只放环境变量或卡机本地 `config.json`。

---

## 9. 做完请回复队友的检查清单

复制填写：

```text
[ ] 路径：A 测试 / B 正式
[ ] node 版本：
[ ] git 分支：harness-syncraft-w7900d
[ ] tmux 会话：
[ ] 是否出现 login_ok：
[ ] 是否出现 ready：
[ ] gamemode（正式）：
[ ] 是否出现 step：
[ ] 轨迹目录是否有 jsonl：
[ ] 卡住的报错原文（如有）：
```
