# W7900D 上执行（仅卡机步骤）

本机已把代码推进 GitHub fork：`https://github.com/laisweet/UltimateMCAgent`  
分支：`harness-syncraft-w7900d`  

你在 W7900D **Console** 里按顺序执行下面命令即可（前面的打包/上传本机已做完）。

准备好：**offline 密码**（与本机 `mc-agent-api/config.json` 的 `auth.password` 相同）、角色名 `Eyjafjalla`。

---

## 1. 克隆仓库

```bash
sudo -i
cd ~
git clone -b harness-syncraft-w7900d --depth 1 https://github.com/laisweet/UltimateMCAgent.git mc-agent
cd ~/mc-agent
ls harness actor planner perceiver tripartite RULES.md mc-agent-api
```

若 `git` 提示未安装：先装 git，再重跑本步。

---

## 2. 安装 Node 依赖并写 API 配置

```bash
node -v
npm -v
cd ~/mc-agent/mc-agent-api
npm install
cp config.syncraft.example.json config.json
```

编辑密码（把 `CHANGE_ME` 换成你的 offline 密码）：

```bash
nano config.json
```

确认这几项后保存（`Ctrl+O` 回车，`Ctrl+X`）：

- `minecraft.host` = `syncraft.ericzh.xyz`
- `minecraft.port` = `25565`
- `http.host` = `127.0.0.1`
- `http.port` = `18900`
- `auth.password` = 你的密码（不是 `CHANGE_ME`）
- `allowedUsers` 含 `Eyjafjalla`

快速检查：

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

在 tmux 里：

```bash
cd ~/mc-agent/mc-agent-api
npm start
```

看到监听 `18900` 后：`Ctrl+B`，再按 `D`。

探活：

```bash
tmux ls
curl -sS -m 5 -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18900/api/v1/status || echo fail
```

不是 `Connection refused` 即可继续。

---

## 4. 启动 Harness

```bash
cd ~/mc-agent
tmux new -s harness-compete
```

在新 tmux 里（**必须再 export 一次**）：

```bash
cd ~/mc-agent
export PYTHONPATH="$HOME/mc-agent:$HOME/mc-agent/planner"
export MC_AGENT_USER='Eyjafjalla'
export MC_AGENT_PASSWORD='这里填与 config.json 相同的密码'
python3 -m harness harness/examples/competition.w7900d.syncraft.json --allow-any-gamemode
```

期望日志顺序：`login_ok` → `ready` → `subgoal` → `step`  
正常后：`Ctrl+B`，再 `D`。

---

## 5. 验收

```bash
tmux ls
ls -lt ~/mc-agent/runs/harness_w7900d/
LATEST=$(ls -t ~/mc-agent/runs/harness_w7900d/traj_*.jsonl | head -1)
tail -n 5 "$LATEST"
```

应有 `mc-api`、`harness-compete`，且 jsonl 非空。

---

## 常用

```bash
# 看日志
tmux attach -t harness-compete    # 脱离: Ctrl+B D
tmux attach -t mc-api

# 停止
tmux kill-session -t harness-compete
tmux kill-session -t mc-api

# 更新代码后
cd ~/mc-agent
git fetch origin
git checkout harness-syncraft-w7900d
git pull --ff-only
# 再按需重启 tmux 里的 npm start / harness
```
