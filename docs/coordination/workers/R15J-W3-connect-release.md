# 原W3：消费现有无Pod退账契约，完成实际调用

原分支/工作树继续，合中央 `coordination-round15h-handoff-review-v1`。模板去冗余affinity已独立验收，原调度小修关闭，不重写。与W1/W2现在同时启动；现有契约已在中央，不再仅交“证据计数、等待契约”。

## 立即可以开始

1. 读取 `contracts/r15-never-created-release.schema.json`、example和Policy handler/store。补Runtime policy client请求/响应类型、角色token调用新端点，不能把ObjectUID空串塞给旧释放接口，不能猜Pod UID。观察计数满足条件后必须产生真实新API调用并处理确认/拒绝/503。
2. 当前只LIST Deployment还不够证明controllers/jobs都空。覆盖该试点准入允许的Pod、Deployment、ReplicaSet、StatefulSet、DaemonSet、Job等可能产Pod对象，确认完整查询成功；对原两owner受管Namespace收集，按可信workspace/实例关联，存在对象/未知归属/任一LIST失败不能声明空。需要补RBAC时只列必需资源动词，保留两owner范围。
3. 证据按owner/workspace/build/reservation/spec_revision区分，实例换代清旧计数；至少两次合格完整扫描后才请求，不能把旧实例空扫描用于新构建。正常已见Pod的UID/缺失/活对象释放路径继续保持。
4. Runtime只提供Kube列表证据。官方Coder原构建及最新stop/delete状态由W2在Policy内读取校验，避免给Runtime新增Coder管理凭据；终止提示字段按W2的小份修订对齐，不能自行认为空对象就代表官方已终止。

## 何时等待W2

客户端/完整扫描/失败与换代测试可马上做；最终端到端确认等W2修好已删410读取、job.status与最新stop/delete核验。先拿字段/样例就能写代码，不等GPU模块或完整镜像。若需要改共享字段，先交统筹/W2，勿各造一版。

用本机Runtime→实际Policy HTTP→随机PG→合成官方Coder协议组件证明：两次完整空扫描后失败/已停止实例退账恰一次；重放不多退；控制器/Job仍存在、LIST失败、queued/running、旧实例或后端503均保留；还要复跑原活Pod停止观察保护。不能只数请求或在假的Policy handler中无条件返回released=true。

交源码/最小必要部署RBAC差异与 `W3-R15J.md`，不root/集群/现场库/模板发布。GPU调度消费等W2后续可执行GPU契约，再与W4表单并行；不等W1新环境镜像。
