# 第二轮派工：官方 Coder + 独立 Lab 服务

用户新增蓝图后，采用 `../ADR-002-OFFICIAL-CODER.md`。第一轮三份报告已直接读取，代码完整导入统筹评审分支，但未通过集成验收、未部署。

第二轮共同 Git ref：`coordination-round2-v1`，仓库 `/home/jay1an/coder/development`。该标签是**修订起点，不是已验收发布版**，包含需要修复的第一轮代码。

| Worker | 本轮重点 | 直接复制的提示词 |
| --- | --- | --- |
| W1 | 官方 Coder 候选、存储真实幂等、开通执行与恢复方案 | [R2-W1](R2-W1-platform-storage.md) |
| W2 | 取消源码 hook，公开 API/模板适配、内部权限隔离与 v1.1 契约 | [R2-W2](R2-W2-policy-api.md) |
| W3 | 统一协议与 Namespace、真实对象对账、零配额和引导顺序 | [R2-W3](R2-W3-runtime.md) |
| W4 | 独立 Portal，通过真实接口使用 Coder 原生连接能力 | [R2-W4](R2-W4-portal.md) |

先将 R2-W1/W2/W3 分别发送给对应原 worker。W2/W3 优先给出不修改 Coder 源码的可信链路与机器可读契约，由统筹冻结，再让 W4 做真实联调。W4 可以先交独立页面设计，不能把 fixture 当真实产品。

所有 root、宿主机和集群管理写操作继续留到用户与统筹联合验收。已有 worktree 可保留并从新标签创建新分支，不必删除旧成果，也不要再次 cherry-pick 第一轮提交。
