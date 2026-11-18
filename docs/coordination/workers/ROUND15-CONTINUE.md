# R15F后继续：先CPU，镜像与型号链并行

先读 `docs/reports/COORDINATOR-R15F.md`。共同基线 `coordination-round15f-cpu-ready-v1`，原工作树/分支，禁止重做Home、身份、旧矩阵或整包SHA。

**发送顺序明确：W1、W2、W4三份可同步发送；现场发现的模板导入修订也可立即交原W3，与三者并行。** W3的Runtime小修已通过并上线，新任务仅为真实模板导入，见 [现场报告](../../reports/COORDINATOR-R15G-LIVE.md)。W1下载构建与W2契约互不等待；W4现有版本管理/客户端可先做，型号表单等待W2第一份可执行契约。原W3当前CPU任务无需等W2；后续型号消费才等W2契约，W4也接型号，不必等W2所有测试/镜像完工。统筹CPU验证使用已有镜像，不等这些功能。

| 原worker | 提示词 |
| --- | --- |
| W1 | [R15G-W1-build-now.md](R15G-W1-build-now.md) |
| W2 | [R15G-W2-types-and-atomicity.md](R15G-W2-types-and-atomicity.md) |
| W3 | [R15G-W3-real-import.md](R15G-W3-real-import.md) |
| W4 | [R15G-W4-client-and-management.md](R15G-W4-client-and-management.md) |

worker仍不root/集群/真实库/导入/网关写。所有新下载仅W1持统一锁经Mac代理，合计≤5,000,000B/s；禁止隐藏安装器绕过或多路各5MB/s。W3既有静态/UPDATE检查已过，不再重复返工；仅修真实模板导入，再由统筹继续CPU生命周期。
