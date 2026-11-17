# 原 W1：只改残留的采集配置

沿用原工作树/分支，合入 `coordination-round12f-review-v1`。不新增 worker。

统筹已构建真实 collector 镜像，Go、连续第二次发布与消费者链已过；不要重写 collector，不重跑整包 SHA 或封装发布包。

还有两项实际配置遗漏：

1. `deploy/lab-resources/gpu-collector.yaml` 的 `TELEMETRY_NAMESPACE` 仍是 `lab-coder-telemetry`；`lab-resources.yaml` 的 reader 默认也仍是旧位置。reader 的 Role/RoleBinding metadata.namespace 也还指向旧位置。把这些源清单的 env 和读/写 RBAC 全部改为候选 `lab-resources`，与现网覆盖层一致。不要写旧 namespace。
2. 当前 Debian/Postgres 基础镜像没有 NVIDIA 环境变量，只有 `runtimeClassName: nvidia` 不足以声明 utility 注入。采集容器显式设 `NVIDIA_VISIBLE_DEVICES=all`、`NVIDIA_DRIVER_CAPABILITIES=utility`。保留非 root、只读根、drop ALL、无 hostPath/宿主 Socket、不申请 `nvidia.com/gpu`。更新源码头注释，不再称通过已删除的 host mounts 读取。

只修这几处配置/说明，检查最终清单的读写位置和 runtime 配置，短报告 `docs/reports/W1-R12G.md`。真实两节点四卡只能由统筹部署后认定；不要伪造通过。不 sudo、不集群写、不读 live 私有凭据、不清共享镜像。统筹已在实际部署覆盖层准备上述值，不需你重复构建镜像。
