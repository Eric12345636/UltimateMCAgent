# W7900D 上执行（仅卡机步骤 · 走镜像）

代码在：`https://github.com/laisweet/UltimateMCAgent`  
分支：`harness-syncraft-w7900d`  

直连 GitHub 慢时，**一律用镜像**。

准备：

- **测试服 syncraft**：角色 `Eyjafjalla`；密码 = 本机 offline `config.json` 的 `auth.password`
- **正式赛**：正式 Bot 角色 **`Eyjafjalla`**；密码 = 皮肤站密码（只放环境变量，勿提交 git）

---

## 1. 用镜像克隆

```bash
sudo -i
cd ~

git clone -b harness-syncraft-w7900d --depth 1 \
  https://gitclone.com/github.com/laisweet/UltimateMCAgent.git mc-agent

cd ~/mc-agent
ls harness actor planner perceiver tripartite RULES.md mc-agent-api
```

超时备用：

```bash
git clone -b harness-syncraft-w7900d --depth 1 \
  https://ghfast.top/https://github.com/laisweet/UltimateMCAgent.git mc-agent
```

或：

```bash
git clone -b harness-syncraft-w7900d --depth 1 \
  https://gh-proxy.com/https://github.com/laisweet/UltimateMCAgent.git mc-agent
```

---

## 2. 安装 Node.js / npm（解决 `npm: not found`）

```bash
command -v node || true
command -v npm || true
node -v 2>/dev/null || true
npm -v 2>/dev/null || true
```

若没有 `npm` / `node`，用 apt（**不依赖 GitHub**）：

```bash
sudo apt-get update
sudo apt-get install -y nodejs npm
hash -r
node -v
npm -v
```

期望：`node -v` 显示 **v18 或更高**。  
若仍是 v12 等过旧版本，做文末「附录 B」装 Node 20。

---

## 3. 用国内 npm 源装依赖并写配置

```bash
cd ~/mc-agent/mc-agent-api
npm install --registry=https://registry.npmmirror.com

cp config.syncraft.example.json config.json
nano config.json
```

把 `auth.password` 改成你的密码；确认：

- `minecraft.host` = `syncraft.ericzh.xyz`
- `minecraft.port` = `25565`
- `http.host` = `127.0.0.1`
- `http.port` = `18900`
- `allowedUsers` 含 `Eyjafjalla`

保存：`Ctrl+O` 回车，`Ctrl+X`。

```bash
python3 - <<'PY'
import json
c=json.load(open('config.json',encoding='utf-8'))
assert c['minecraft']['host']=='syncraft.ericzh.xyz'
assert c['auth']['password'] not in ('', 'CHANGE_ME')
print('config OK')
PY
getent hosts syncraft.ericzh.xyz || ping -c 2 syncraft.ericzh.xyz
```

---

## 4. 启动 mc-agent-api

```bash
cd ~/mc-agent/mc-agent-api
tmux new -s mc-api
```

tmux 内：

```bash
cd ~/mc-agent/mc-agent-api
npm start
```

见 `18900` 后：`Ctrl+B`，再 `D`。

```bash
tmux ls
curl -sS -m 5 -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18900/api/v1/status || echo fail
```

---

## 5. 启动 Harness

```bash
cd ~/mc-agent
tmux new -s harness-compete
```

tmux 内：

```bash
cd ~/mc-agent
export PYTHONPATH="$HOME/mc-agent:$HOME/mc-agent/planner"
export MC_AGENT_USER='Eyjafjalla'
export MC_AGENT_PASSWORD='这里填与 config.json 相同的密码'
python3 -m harness harness/examples/competition.w7900d.syncraft.json --allow-any-gamemode
```

期望：`login_ok` → `ready` → `step`。然后 `Ctrl+B`，`D`。

---

## 6. 验收

```bash
tmux ls
ls -lt ~/mc-agent/runs/harness_w7900d/
```

---

## 7. 正式赛（Bot = Eyjafjalla）

裁判公布 HTTPS `api` 后，卡机**不必**再自建连 syncraft 的 API；Harness 直连裁判。

```bash
cd ~/mc-agent
cp harness/examples/competition.formal.example.json my_formal.json
nano my_formal.json
```

只改 `"api"` 为裁判地址；`"username"` 保持 `Eyjafjalla`。保存退出。

```bash
cd ~/mc-agent
tmux new -s harness-compete
```

tmux 内：

```bash
cd ~/mc-agent
export PYTHONPATH="$HOME/mc-agent:$HOME/mc-agent/planner"
export MC_AGENT_USER='Eyjafjalla'
export MC_AGENT_PASSWORD='皮肤站密码'
python3 -m harness my_formal.json
```

正式赛**不要**加 `--allow-any-gamemode`（需 `ready` 且 `survival`）。

---

## 附录 A：镜像速查

| 用途 | 地址 |
|---|---|
| git | `https://gitclone.com/github.com/laisweet/UltimateMCAgent.git` |
| git 备用 | `https://ghfast.top/https://github.com/laisweet/UltimateMCAgent.git` |
| npm | `https://registry.npmmirror.com` |

## 附录 B：apt 的 Node 过旧时（装 Node 20，走 npmmirror）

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

然后再从 **第 3 步** `npm install` 继续。
