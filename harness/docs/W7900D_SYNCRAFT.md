# W7900D × syncraft 完整逐步方案（不跳步）

本文按顺序执行。每一步做完再进下一步。  
目标拓扑：

```text
你的 Windows 电脑                W7900D 容器（AIA Console）
  打包 zip 并上传    ──►          ① mc-agent-api 监听 127.0.0.1:18900
                                  ② bot 连 Minecraft：syncraft.ericzh.xyz:25565
                                  ③ python -m harness 连本机 API
```

---

## 第 A 部分：在你自己的 Windows 电脑上做

### 步骤 A1 — 打开 PowerShell，进入仓库

1. 按 `Win + X`，打开 **Windows PowerShell** 或 **终端**。
2. 执行：

```powershell
cd "D:\MC agent"
pwd
```

期望：当前目录显示为 `D:\MC agent`。

---

### 步骤 A2 — 确认本机已有 offline 密码（稍后卡机要用）

执行：

```powershell
Get-Content ".\mc-agent-api\config.json" | Select-String -Pattern "password"
```

你会看到类似 `"password": "……"` 的一行。  
**把这串密码复制到记事本**，后面步骤 C5 / D2 要用。不要发到公开群。

角色名固定用：`Eyjafjalla`。

---

### 步骤 A3 — 打包上传文件

仍在 `D:\MC agent` 下执行：

```powershell
powershell -ExecutionPolicy Bypass -File ".\harness\scripts\pack_w7900d.ps1"
```

期望输出末尾类似：

```text
files …… -> D:\MC agent\_upload_harness_w7900d.zip bytes ……
OK: D:\MC agent\_upload_harness_w7900d.zip
```

检查文件是否存在：

```powershell
Get-Item ".\ _upload_harness_w7900d.zip" -ErrorAction SilentlyContinue
Get-Item ".\_upload_harness_w7900d.zip"
```

期望：能列出该 zip，体积大于 0。

---

### 步骤 A4 — 用面板把 zip 传到 W7900D

1. 打开浏览器，登录 AIA / Incus 控制台。
2. 进入你的 **W7900D** 实例页面。
3. 使用面板的 **上传文件 / Upload**（或等价功能），把本机文件上传到容器家目录：

```text
D:\MC agent\_upload_harness_w7900d.zip
```

4. 上传完成后，记住它在容器里的路径，常见为：

```text
~/_upload_harness_w7900d.zip
```

若面板上传到别的目录，下一步用 `ls` 找到实际路径即可。

---

## 第 B 部分：进入 W7900D Console

### 步骤 B1 — 打开终端

1. 在 W7900D 实例页，点击右侧 **「终端」/ Console**。
2. 出现 Linux shell 提示符（如 `root@…` 或 `ubuntu@…`）。

### 步骤 B2 — 如需则升 root

执行：

```bash
whoami
```

若不是 `root`，再执行：

```bash
sudo -i
whoami
```

期望：输出 `root`（或你确认有写家目录、装软件的权限的账号）。

### 步骤 B3 — 看磁盘与家目录

```bash
df -h ~
pwd
ls -lh ~/_upload_harness_w7900d.zip
```

期望：

- `df` 有足够剩余空间（建议至少数 GB，因为还要 `npm install`）。
- `ls` 能看到 zip，大小与本机接近，不是 0。

若 `ls` 报 No such file：

```bash
find ~ -name '_upload_harness_w7900d.zip' 2>/dev/null
```

用找到的真实路径替换下文的 `~/_upload_harness_w7900d.zip`。

---

## 第 C 部分：解压并安装 mc-agent-api

### 步骤 C1 — 建工作目录并解压

逐条执行：

```bash
mkdir -p ~/mc-agent
cd ~/mc-agent
python3 -m zipfile -e ~/_upload_harness_w7900d.zip .
```

若 zip 不在家目录，改成实际路径，例如：

```bash
python3 -m zipfile -e /path/to/_upload_harness_w7900d.zip .
```

### 步骤 C2 — 核对解压结果

```bash
cd ~/mc-agent
ls
ls harness actor planner perceiver tripartite RULES.md mc-agent-api
ls mc-agent-api/package.json mc-agent-api/config.syncraft.example.json
ls harness/examples/competition.w7900d.syncraft.json
```

期望：上述路径都存在，无 “No such file”。

### 步骤 C3 — 检查 Node.js

```bash
node -v
npm -v
```

期望：`node` 为 **v18 或更高**（如 `v20.x`），`npm` 有版本号。

若提示 `command not found`：按你们 AIA 环境安装 Node 18+ 后再从 **步骤 C3** 重来（不要跳过安装）。

### 步骤 C4 — 安装 API 依赖

```bash
cd ~/mc-agent/mc-agent-api
npm install
```

等待结束。期望：最后无红色 error；目录下出现 `node_modules/`：

```bash
ls node_modules | head
```

### 步骤 C5 — 生成并填写 config.json

```bash
cd ~/mc-agent/mc-agent-api
cp config.syncraft.example.json config.json
```

用编辑器打开（任选一种）：

```bash
nano config.json
```

或：

```bash
vi config.json
```

把文件改成下面结构（**只改 password 那一串**，其余保持）：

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
    "password": "这里粘贴步骤A2记下的密码",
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

保存退出：

- `nano`：`Ctrl+O` 回车，再 `Ctrl+X`
- `vi`：按 `Esc`，输入 `:wq` 回车

核对（密码会被显示，注意周围无人窥屏）：

```bash
cd ~/mc-agent/mc-agent-api
python3 - <<'PY'
import json
c=json.load(open('config.json',encoding='utf-8'))
assert c['minecraft']['host']=='syncraft.ericzh.xyz'
assert c['http']['port']==18900
assert c['auth']['password'] and c['auth']['password']!='CHANGE_ME'
print('config OK', 'user allowed', c['auth']['allowedUsers'])
PY
```

期望：打印 `config OK`。若断言失败，回到本步骤改 `config.json`。

### 步骤 C6 — 确认卡机能解析游戏服

```bash
getent hosts syncraft.ericzh.xyz || true
ping -c 3 syncraft.ericzh.xyz || true
```

期望：能解析到 IP，或 ping 有回复。  
若完全不通：先解决容器出网 / DNS，再继续（否则 bot 登不进 Minecraft）。

---

## 第 D 部分：启动 mc-agent-api

### 步骤 D1 — 用 tmux 开 API 会话

```bash
command -v tmux >/dev/null || { echo '请先安装 tmux'; exit 1; }
cd ~/mc-agent/mc-agent-api
tmux new -s mc-api
```

进入 tmux 后，**只在这个窗口里**执行：

```bash
cd ~/mc-agent/mc-agent-api
npm start
```

期望日志中出现类似：

```text
listening on 127.0.0.1:18900
```

（具体文案以源站为准，关键是 HTTP 已在 18900 监听。）

### 步骤 D2 — 脱离 tmux（不要停掉进程）

1. 先按键盘：`Ctrl+B`
2. 松开后，再按一次：`D`（detach）

你应回到普通 shell，且 API 仍在后台跑。

确认会话还在：

```bash
tmux ls
```

期望列表里有 `mc-api`。

### 步骤 D3 — 探活 API 端口

```bash
ss -lntp | grep 18900 || netstat -lntp 2>/dev/null | grep 18900 || true
curl -sS -m 5 -o /tmp/api_status_body.txt -w "http_code=%{http_code}\n" http://127.0.0.1:18900/api/v1/status || echo "curl_failed"
head -c 200 /tmp/api_status_body.txt; echo
```

期望：

- 端口在听；或
- `curl` 不是 `Connection refused`（无 token 时 401/200 都可以接受）。

若是 `Connection refused`：

```bash
tmux attach -t mc-api
```

看报错 → 修好后重新 `npm start` → 再 `Ctrl+B` `D` → 重做步骤 D3。

---

## 第 E 部分：启动 Harness

### 步骤 E1 — 设置环境变量

在**普通 shell**（不要进 mc-api 那个还在跑 npm 的前台窗，除非你另开了窗）执行：

```bash
cd ~/mc-agent
export PYTHONPATH="$HOME/mc-agent:$HOME/mc-agent/planner"
export MC_AGENT_USER='Eyjafjalla'
export MC_AGENT_PASSWORD='这里粘贴与 config.json 里 auth.password 完全相同的密码'
```

注意：`MC_AGENT_PASSWORD` 左右不要多空格；用英文单引号包住。

验证环境变量非空（不打印密码内容）：

```bash
echo "USER=$MC_AGENT_USER"
python3 - <<'PY'
import os
p=os.environ.get('MC_AGENT_PASSWORD') or ''
print('PASSWORD_LEN', len(p))
assert p, 'MC_AGENT_PASSWORD empty'
PY
```

### 步骤 E2 — 先 dry-config（不登录）

```bash
cd ~/mc-agent
python3 -m harness harness/examples/competition.w7900d.syncraft.json --dry-config
```

期望：打印 JSON，其中：

- `"api": "http://127.0.0.1:18900/api/v1"`
- `"username": "Eyjafjalla"`
- `"policy": "rules"`

若 `ModuleNotFoundError`：

```bash
echo "$PYTHONPATH"
ls "$HOME/mc-agent/harness" "$HOME/mc-agent/planner/planner"
export PYTHONPATH="$HOME/mc-agent:$HOME/mc-agent/planner"
python3 -m harness harness/examples/competition.w7900d.syncraft.json --dry-config
```

### 步骤 E3 — tmux 里正式跑 Harness

```bash
cd ~/mc-agent
tmux new -s harness-compete
```

在新 tmux 窗口里**再设一次环境变量**（新会话不会继承你在外面 export 的变量，除非你写进了 `~/.bashrc`）：

```bash
cd ~/mc-agent
export PYTHONPATH="$HOME/mc-agent:$HOME/mc-agent/planner"
export MC_AGENT_USER='Eyjafjalla'
export MC_AGENT_PASSWORD='这里再次粘贴同一密码'
python3 -m harness harness/examples/competition.w7900d.syncraft.json --allow-any-gamemode
```

说明：`--allow-any-gamemode` 仅用于测试服；正式赛不要加。

### 步骤 E4 — 看启动是否成功

在 harness 窗口日志中，按时间顺序期望出现类似行（JSON）：

1. `login_ok` — 登录 API 成功  
2. `ready` — bot 就绪（可能含 `pos`）  
3. `subgoal` — Planner 下发子目标  
4. `step` — Actor 开始逐步行动  

若停在报错：

| 日志/现象 | 回到哪一步 |
|---|---|
| `connection refused` / transport | 第 D 部分，API 没起来 |
| `invalid_credentials` / auth | 步骤 C5 / E1 密码不一致 |
| 长时间 `not_ready` | 游戏服 syncraft 或 readiness；看 `tmux attach -t mc-api` |
| Python 缺模块 | 步骤 E2 的 PYTHONPATH |

### 步骤 E5 — 脱离 Harness 窗口（保持运行）

日志正常往后刷之后：

1. `Ctrl+B`
2. 再按 `D`

确认两个会话都在：

```bash
tmux ls
```

期望同时有：

```text
mc-api: …
harness-compete: …
```

### 步骤 E6 — 确认轨迹文件在写

```bash
mkdir -p ~/mc-agent/runs/harness_w7900d
ls -lt ~/mc-agent/runs/harness_w7900d/
```

期望：出现 `traj_….jsonl`，且过一会儿 `ls -l` 体积在增加。

查看最后几行：

```bash
LATEST=$(ls -t ~/mc-agent/runs/harness_w7900d/traj_*.jsonl | head -1)
echo "FILE=$LATEST"
tail -n 3 "$LATEST"
```

---

## 第 F 部分：日常查看 / 停止

### 查看 API 日志

```bash
tmux attach -t mc-api
```

看完脱离：`Ctrl+B`，再 `D`。

### 查看 Harness 日志

```bash
tmux attach -t harness-compete
```

看完脱离：`Ctrl+B`，再 `D`。

### 停止 Harness（保留 API）

```bash
tmux attach -t harness-compete
```

前台按 `Ctrl+C` 结束进程，然后：

```bash
# 若会话空了可关掉
tmux kill-session -t harness-compete
```

或直接：

```bash
tmux kill-session -t harness-compete
```

### 停止 API

```bash
tmux attach -t mc-api
```

`Ctrl+C`，或：

```bash
tmux kill-session -t mc-api
```

---

## 第 G 部分：（可选）改用 W7900D 上的 Actor 模型

仅当你已经训好 LoRA，且要用模型策略时再做。默认 **rules 不必做本部分**。

### 步骤 G1 — 确认 serve 已在跑

```bash
curl -sS -m 3 http://127.0.0.1:8000/v1/models || echo 'serve_not_up'
```

若不通，在已有 LoRA 目录按你们原来的 `serve_lora.py` 方式启动到 `127.0.0.1:8000`（另开 `tmux new -s actor-serve`）。

### 步骤 G2 — 复制并改 Harness 配置

```bash
cd ~/mc-agent
cp harness/examples/competition.w7900d.syncraft.json my_run_model.json
```

编辑 `my_run_model.json`，把 `model.policy` 改成 `"model"`（`baseUrl` 保持 `http://127.0.0.1:8000/v1`）。

### 步骤 G3 — 用新配置启动

先停旧 harness（第 F 部分），再：

```bash
cd ~/mc-agent
export PYTHONPATH="$HOME/mc-agent:$HOME/mc-agent/planner"
export MC_AGENT_USER='Eyjafjalla'
export MC_AGENT_PASSWORD='同一密码'
tmux new -s harness-compete
# 进入后再次 export 三个变量，然后：
python3 -m harness my_run_model.json --allow-any-gamemode
```

---

## 第 H 部分：验收清单（全部勾上才算跑通）

按顺序自检，全部满足即成功：

1. [ ] `tmux ls` 里有 `mc-api`
2. [ ] `tmux ls` 里有 `harness-compete`
3. [ ] `curl`/`ss` 显示 `127.0.0.1:18900` 可连
4. [ ] Harness 日志出现过 `login_ok`
5. [ ] Harness 日志出现过 `ready`
6. [ ] Harness 日志出现过至少一条 `step`
7. [ ] `runs/harness_w7900d/traj_*.jsonl` 存在且非空
8. [ ]（建议）游戏里能看到 `Eyjafjalla` 在 syncraft 上在线/活动

---

## 附录：本机一键重打包命令（改代码后）

在 Windows：

```powershell
cd "D:\MC agent"
powershell -ExecutionPolicy Bypass -File ".\harness\scripts\pack_w7900d.ps1"
```

再上传新 zip → 在卡机：

```bash
cd ~/mc-agent
python3 -m zipfile -e ~/_upload_harness_w7900d.zip .
# 若只更新了 Python 代码，一般不用重装 npm
# 若更新了 mc-agent-api 依赖，再到 mc-agent-api 里 npm install
```

然后按第 D → E 重启 API / Harness。

---

## 附录：正式赛时要改什么（现在先不用做）

| 项 | 测试（本文） | 正式赛 |
|---|---|---|
| Minecraft | syncraft.ericzh.xyz | 裁判岛 |
| API | 卡机自建 :18900 | 裁判 `https://…/api/v1`（卡机可不再自建 API） |
| 账号 | offline `Eyjafjalla` | 皮肤站正式角色 |
| 启动参数 | 带 `--allow-any-gamemode` | **去掉**该参数，等 `survival` |
