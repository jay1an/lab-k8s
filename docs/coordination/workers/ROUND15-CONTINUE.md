# R15F后继续：先CPU，镜像与型号链并行

**最新派工已由 [ROUND15J](ROUND15J.md) 替代：W1/W2/W3现在同步发送，W4现有交付先由统筹验收；不要重发下方历史R15H任务。**

先读 `docs/reports/COORDINATOR-R15F.md`。W1/W2/W4共同基线 `coordination-round15f-cpu-ready-v1`，原工作树/分支，禁止重做Home、身份、旧矩阵或整包SHA。**现场最新：W3 R15G真实导入已通过，改按R15H修调度条件，原W2补无Pod失败退账契约/后端；见 `COORDINATOR-R15H.md`，不重发旧导入任务。**

**发送顺序明确：W1、W2、W4三份可同步发送；R15H调度条件小修也可立即交原W3，与三者并行。** W3的Runtime已上线，真实模板导入也已通过；W3先修调度条件，W2先交无Pod失败退账小契约，再由W3接观察，见 [现场报告](../../reports/COORDINATOR-R15H.md)。W1下载构建与W2契约互不等待；W4现有版本管理/客户端可先做，型号表单等待W2第一份可执行契约。原W3调度小修无需等W2；无Pod释放观察接线和后续型号消费各等W2对应的小契约，W4也接型号，不必等W2所有测试/镜像完工。统筹CPU验证使用已有镜像，不等这些功能。

| 原worker | 提示词 |
| --- | --- |
| W1 | [R15G-W1-build-now.md](R15G-W1-build-now.md) |
| W2 | [R15H-W2-never-created-release.md](R15H-W2-never-created-release.md)优先小交付；原[R15G](R15G-W2-types-and-atomicity.md)继续 |
| W3 | [R15H-W3-cpu-affinity.md](R15H-W3-cpu-affinity.md)（替代已通过的R15G导入修复） |
| W4 | [R15G-W4-client-and-management.md](R15G-W4-client-and-management.md) |

worker仍不root/集群/真实库/导入/网关写。所有新下载仅W1持统一锁经Mac代理，合计≤5,000,000B/s；禁止隐藏安装器绕过或多路各5MB/s。W3既有静态/UPDATE/导入检查已过，不再重复返工；先修冗余调度条件，再按W2小契约接无Pod失败释放，由统筹继续CPU生命周期。
