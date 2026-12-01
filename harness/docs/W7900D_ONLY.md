# W7900D 上执行（仅卡机步骤 · 走镜像）

代码在：`https://github.com/laisweet/UltimateMCAgent`  
分支：`harness-syncraft-w7900d`  

直连 GitHub 慢时，**一律用镜像**（下面默认镜像；若某镜像挂了，换附录备用）。

准备好：offline 密码、角色名 `Eyjafjalla`。

---

## 1. 用镜像克隆

```bash
sudo -i
cd ~

# 默认镜像（gitclone）
git clone -b harness-syncraft-w7900d --depth 1 \
  https://gitclone.com/github.com/laisweet/UltimateMCAgent.git mc-agent

cd ~/mc-agent
ls harness actor planner perceiver tripartite RULES.md mc-agent-api
```

若报错/超时，依次试：

```bash
# 备用 1
git clone -b harness-syncraft-w7900d --depth 1 \
  https://ghfast.top/https://github.com/laisweet/UltimateMCAgent.git mc-agent

# 备用 2
git clone -b harness-syncraft-w7900d --depth 1 \
  https://gh-proxy.com/https://github.com/laisweet/UltimateMCAgent.git mc-agent
```

---

## 2. npm 走国内源并安装

```bash
node -v
npm -v
cd ~/mc-agent/mc-agent-api

# 本项目目录使用 npmmirror（不改全局也行）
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

## 3. 启动 mc-agent-api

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

## 4. 启动 Harness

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

## 5. 验收

```bash
tmux ls
ls -lt ~/mc-agent/runs/harness_w7900d/
```

---

## 更新代码（也走镜像）

```bash
cd ~/mc-agent
git remote set-url origin https://gitclone.com/github.com/laisweet/UltimateMCAgent.git
git fetch origin
git checkout harness-syncraft-w7900d
git pull --ff-only origin harness-syncraft-w7900d
```

---

## 附录：镜像速查

| 用途 | 地址 |
|---|---|
| git 默认 | `https://gitclone.com/github.com/laisweet/UltimateMCAgent.git` |
| git 备用 | `https://ghfast.top/https://github.com/laisweet/UltimateMCAgent.git` |
| git 备用 | `https://gh-proxy.com/https://github.com/laisweet/UltimateMCAgent.git` |
| npm | `https://registry.npmmirror.com` |
