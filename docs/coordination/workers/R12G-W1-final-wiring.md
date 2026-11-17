# 原 W1：只改残留的采集配置

沿用原工作树/分支，合入 `coordination-round12gpu-review-v1`。不新增 worker。

统筹已构建并试部署真实 collector 镜像。两台节点均读到两张 Tesla T4、15360MiB/卡，非 root/只读根可运行。**真实持续更新未通过，已暂停本轮 DaemonSet；此前第二次发布测试仅是假 API，不能当真实 API 已通过。** 不重写 collector，不重跑整包 SHA 或封装发布包。

先修真实更新故障，再顺手补两项配置遗漏：

0. **最高优先：已有对象不能把 resourceVersion 带进 POST。** `collector/main.go` 的 publish 先 GET 得到版本，却仍把带该版本的对象 POST 到集合端点。现场第一次创建成功，后续全部 500；真实 API 消息是 `resourceVersion should not be set on objects to be created`。同一已有对象去掉版本后 POST 返回正常 AlreadyExists/409。dry-run 没有触发存储层校验，所以此前漏掉。
   - 已存在对象使用带当前 resourceVersion 的 PUT；不存在对象使用不带版本的 POST；必要的创建竞争 409 再读取并更新。不要把任意 500 当冲突吞掉，也不要通过反复删 ConfigMap 迎合创建流程。
   - 修正 `publish_test.go`：当前假 API 的 POST 无条件 201 并覆盖已有对象，导致第二次更新的断言无效。假 API 必须拒绝带 resourceVersion 的创建请求、同名创建返回 409，验证第二次真正走 PUT、版本递增且样本时间/内容更新。保留消费者读取链。
   - 统筹现场证据在 `target/review-r12f/gpu-post-existing-probe.json` 与 `gpu-first-live-errors.log`；消息已写在这里，无需你连接集群或读 live 凭据。

1. `deploy/lab-resources/gpu-collector.yaml` 的 `TELEMETRY_NAMESPACE` 仍是 `lab-coder-telemetry`；`lab-resources.yaml` 的 reader 默认也仍是旧位置。reader 的 Role/RoleBinding metadata.namespace 也还指向旧位置。把这些源清单的 env 和读/写 RBAC 全部改为候选 `lab-resources`，与现网覆盖层一致。不要写旧 namespace。
2. 当前 Debian/Postgres 基础镜像没有 NVIDIA 环境变量，只有 `runtimeClassName: nvidia` 不足以声明 utility 注入。采集容器显式设 `NVIDIA_VISIBLE_DEVICES=all`、`NVIDIA_DRIVER_CAPABILITIES=utility`。保留非 root、只读根、drop ALL、无 hostPath/宿主 Socket、不申请 `nvidia.com/gpu`。更新源码头注释，不再称通过已删除的 host mounts 读取。

只修上述发布 bug 和几处配置/说明，检查最终清单的读写位置和 runtime 配置，短报告 `docs/reports/W1-R12G.md`。不 sudo、不集群写、不读 live 私有凭据、不清共享镜像。统筹负责重新构建/导入修正镜像和两次真实连续采集验收；你交源码、针对性测试即可，不需重复构建镜像。
