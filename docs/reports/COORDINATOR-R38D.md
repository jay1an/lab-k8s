# R38D · 管理员登记复测与现场发布阻塞

中央产品版本 `e546ffe`，包含 W2 `852894c/b17192c`。W5 的隔离报告使用 `a95b67f`，已确认门户、Policy 和 Terraform，实际 Coder 工作区构建与停止仍待验证。

- 独立 PostgreSQL 目标测试 16/16。管理员登记、发布、成员读取和撤回通过受控仓库样例复测，先前被丢弃的 `creation_options` 已保留。旧授权严格按原型号及规格校验，新等级授权仍可使用已登记的同等级型号。
- 用官方 Coder 2.38.7 和本机独立 PostgreSQL 实际导入了 CPU、标准 GPU、高级 GPU 三份预览。分别读到 0、1、0 张卡。标准模板参数为 `tesla-t4-16gb` 和 `gpu-t4-pytorch-r33`。高级模板保持关闭。此次以各归档的 `pilot.tfvars` 转成官方 `user_variable_values` 导入，归档补带目录条目。真实 Pod、设备和停止回收留给现场工作区验收。
- 现场成员只读查询显示已发布环境 0。用标准模板的实际镜像引用 `lab.local/gpu-dev@sha256:…` 走隔离管理员发布返回 409，因发布目前只接受 `registry.lab.internal/`。当前真实 GPU 镜像是已在两台节点验证过的离线缓存。这个差异处理完，才能给门户发布可选环境。

日志在 `target/review-r38-coordinator/r38d-*`。W5 报告的早期问题由本页补充当前复测状态。

## 转发给 W2 · 接通已批准的离线镜像

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`，从中央 `e546ffe` 复核 `handleAdminPublishEnvironmentVersion`。保留受控仓库发布路径，为管理员确切批准、已有两节点缓存证据的离线镜像提供受信发布入口。优先用精确引用的运维允许清单，默认延续现状。当前输入来自 `deploy/candidate-artifacts/r38-gpu-tiers/profiles/lab-gpu-standard-r38.tfvars`。目录记录的镜像引用、对应模板/版本及其环境参数必须一致。复用本轮登记与撤回流程、已验证镜像和现有缓存。

验收用隔离服务验证当前已批准引用可发布并在成员目录读回，未登记离线引用、浮动标签、错误模板关联继续被拒，既有受控仓库用例保持通过。复现源 `target/review-r38-coordinator/r38d_offline_publish_probe_test.go`。交付本地提交与简短报告，现场参数和真实 T4 创建、停止回收由统筹在联合窗口验收。
