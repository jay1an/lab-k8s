# R15P：CPU连接已真实可用，镜像/Jupyter与GPU并行推进

**复用W1、W2、W3、W5四人，四份提示词可以同步发送，不新增worker。** W4本轮不返工；已交的环境管理UI待实际目录/版本接入后由统筹验收，不重写同一套页面。

驱动前置更新（2026-11-19）：用户已提供两节点580.178.04、各2张T4、每卡15360 MiB输出，facts与W1提示词已更新。W1可以继续CUDA选型/候选构建；不等待GPU后端。下表“等驱动”这一条件现已满足，其他任务依赖不变。

CPU共同产品 `624e1cc`（W3 eb561a9→e215a07，W5 c18e8c6→624e1cc）。先读 `docs/reports/COORDINATOR-R15N-LIVE.md`。现场Policy/Runtime镜像仍为上一轮7c9bffc…/bb8c54c…；本轮通过新模板与两个精确的补充NetworkPolicy跑通网络，未要求再次root导入。新Runtime源码的日志/投影修改并不代表已滚动现场镜像。

| worker | 现在开始 | 时间依赖 |
| --- | --- | --- |
| [W1](R15P-W1-images.md) | 已构建CPU工具镜像的轻量节点交接；CUDA缓存/配方与候选构建 | 驱动580.178.04已提供，CPU包/CUDA准备均可开始，不等GPU后端 |
| [W2](R15P-W2-gpu-refresh.md) | 多卡刷新、容量缩减释放、并发/时效与真实资源接线；Runtime约束响应 | 立即；先交同一gpu对象的两个内部端点schema+样例，再完成全部目标测试 |
| [W3](R15P-W3-jupyter-and-gpu.md) | 先交CPU Jupyter连接方案与新工具profile | Jupyter不等GPU；工具profile只等W1的digest/路径样例，不等CUDA完工；GPU消费等W2内部Decision样例，不等其整批测试 |
| [W5](R15P-W5-qa.md) | 审查目标场景、准备小复现 | 分别等W1/W2/W3对应ref后增量复测，不把旧报告反复整批重跑 |

CPU目前可用，普通成员工作区 `cpu-agent-r15n` 已保留供用户验收，2CPU/4GiB/1活跃workspace；禁止worker停止/删除或读取其Home。GPU保持关闭。四份任务不需要worker接触真实集群/账号/Secret、root或自动联系其他任务。
