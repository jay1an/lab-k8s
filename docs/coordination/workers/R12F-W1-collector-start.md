# W1：只收尾采集器启动和接线

沿用原工作树/分支，保留改动，安全合入 `coordination-round12-review-v1`。读中央 `docs/reports/COORDINATOR-R12.md`。CSV解析和Go测试已过，不重写、不做整包SHA/发布封装、不重跑旧矩阵。

只修三项：

1. 当前候选Resources的 `LAB_RESOURCES_TELEMETRY_NAMESPACE=lab-resources`，你却向旧 `lab-coder-telemetry` 写。将采集写入、读取和RBAC明确统一到候选位置，旧Namespace保持不动。采集器Pod可在新NS，数据/权限目标必须一致。
2. baseline不允许hostPath，当前 `/dev` 和宿主bin/libs挂载方案无法按声明部署。现场有 `RuntimeClass nvidia`，优先用它和必要的NVIDIA utility配置：无GPU资源申请、非privileged、无宿主控制Socket，不降低安全策略。说明容器内nvidia-smi、库和设备的来源，不以只读挂载等同设备权限已解决。
3. 修正真实镜像context/二进制路径：源码目录也叫collector，`go build -o collector ./collector`输出在目录内，COPY collector复制目录。给一条能实际构建、启动的命令，不只改注释。

最少验证：正确二进制非root/只读根启动，至少一次“采集输出→发布ConfigMap→现有Resources读取”的连通测试，覆盖第二次更新。没GPU权限可用明确假SMI+自有假Kube接口测程序链，真实四卡结果仍写待联合。

只改原W1资源范围及 `docs/reports/W1-R12F.md`。不sudo/集群写/读live私有凭据、不启动旧采集器。提交短报告和必要测试，统筹统一部署。
