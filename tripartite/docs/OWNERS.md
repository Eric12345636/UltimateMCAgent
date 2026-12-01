# 人员与版本登记

三人各填一行；改契约时更新 `CONTRACT_VERSION`（与 [../README.md](../README.md) 同步）。

| 角色 | 姓名 | 联系方式 | 实现路径（规则/模型） | 最近对齐日期 |
|---|---|---|---|---|
| Planner |  |  | v0 规则 / v1 模型 |  |
| Perceiver |  |  | v0 规则 / v1 模型 |  |
| Actor |  |  | 基座名 + LoRA 与否 |  |
| Harness 共用（可选） |  |  | 轨迹采集 / 联调 |  |

**当前 CONTRACT_VERSION：** `1.0.0`

## 共享约定

- 本包路径：`tripartite/`（可整体打包发送）
- 接口权威：`docs/INTERFACES.md` + `schemas/` + Python 校验（三者必须一致）
- 训练卡：保底 1× W7900D，**Actor 优先**；Planner/Perceiver 模型训练分时预约
