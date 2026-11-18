# R15F后继续：先CPU，镜像与型号链并行

先读 `docs/reports/COORDINATOR-R15F.md`。共同基线 `coordination-round15f-cpu-ready-v1`，原工作树/分支，禁止重做Home、身份、旧矩阵或整包SHA。

**发送顺序明确：W1、W2、W4三份现在可同步发送；W3当前CPU小修已通过，暂不派新任务。** W1下载构建与W2契约互不等待；W4现有版本管理/客户端可先做，型号表单等待W2第一份可执行契约。拿到契约后再恢复原W3做型号消费，W4也接型号；不必等W2所有测试/镜像完工才开始。统筹CPU验证使用已有镜像，不等这些功能。

| 原worker | 提示词 |
| --- | --- |
| W1 | [R15G-W1-build-now.md](R15G-W1-build-now.md) |
| W2 | [R15G-W2-types-and-atomicity.md](R15G-W2-types-and-atomicity.md) |
| W4 | [R15G-W4-client-and-management.md](R15G-W4-client-and-management.md) |

worker仍不root/集群/真实库/导入/网关写。所有新下载仅W1持统一锁经Mac代理，合计≤5,000,000B/s；禁止隐藏安装器绕过或多路各5MB/s。W3既有静态/UPDATE检查已过，不再重复返工；等待统筹CPU现场结果与后续W2 wire。
