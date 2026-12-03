# Harness — Tripartite 比赛客户端

## 给从未接触过的合作者（W7900D）

**从零逐步说明（推荐发给队友）：**

→ **[docs/W7900D_COLLABORATOR_GUIDE.md](docs/W7900D_COLLABORATOR_GUIDE.md)**

精简版 / 正式赛专页：

- [docs/W7900D_ONLY.md](docs/W7900D_ONLY.md)
- [docs/FORMAL_COMPETE.md](docs/FORMAL_COMPETE.md)

```text
git clone -b harness-syncraft-w7900d --depth 1 \
  https://gitclone.com/github.com/laisweet/UltimateMCAgent.git mc-agent
```

## 本机

```powershell
cd "D:\MC agent"
python -m unittest discover -s harness/tests -v
python -m harness harness/examples/competition.mock.example.json --allow-any-gamemode
```

更长说明（含本机打包 zip 备选）：[docs/W7900D_SYNCRAFT.md](docs/W7900D_SYNCRAFT.md)
