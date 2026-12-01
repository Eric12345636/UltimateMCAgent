# Harness — Tripartite 比赛客户端

Planner + Perceiver + Actor → `mc-agent-api`。

## W7900D × syncraft 真跑（主文档）

**逐步、不跳步的完整指令：**

→ **[docs/W7900D_SYNCRAFT.md](docs/W7900D_SYNCRAFT.md)**

从本机打包、面板上传、Console 解压、`npm install`、改 `config.json`、双 tmux 启动 API/Harness，到验收清单，全部按步骤写清。

本机打包：

```powershell
cd "D:\MC agent"
powershell -ExecutionPolicy Bypass -File .\harness\scripts\pack_w7900d.ps1
```

## 本机快速命令

```powershell
cd "D:\MC agent"
python -m unittest discover -s harness/tests -v
python -m harness harness/examples/competition.mock.example.json --allow-any-gamemode
python -m harness harness/examples/competition.local.example.json --dry-config
```

## 闸门摘要

1. `POST {api}/auth/login`
2. `ready: true`（正式赛还要 `gamemode: survival`；测试可用 `--allow-any-gamemode`）
3. 再跑 P → V → A

皮肤站 Yggdrasil（赛服侧）：`https://skin.nmo.net.cn/api/yggdrasil` — **不是**登录用户名。
