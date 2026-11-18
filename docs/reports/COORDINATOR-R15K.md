# R15K：合流、实际组件联合测试、只读镜像复验与CPU现场推进

R15L补充：本报告下述 `993d1311…` / `949a…` 只读运行证据对应 **r15j旧归档**，不证明后续r15k wrapper镜像。新r15k归档由W5在R15L独立补测，范围与未测项见 [R15L统筹复核](COORDINATOR-R15L-REVIEW.md)。原始结果保留。

2026-11-18，新加坡时间。用户授权继续下一步。已合 W2 R15J `a7b5342/5b9576a→830d3fd/3344259`、W3 `dc6e0b7→fd18389`、W1 G/J `a3d8c6a/48be642→bc93a49/f8e6bd3`。本轮没有下载新包、sudo/节点导入、Policy生产迁移、Home/NFS/网关变更。

## 已通过

- Policy原目标与中央真实官方协议回归均过，包含已删对象include_deleted读回、job.status/最新stop-delete核验、显式完整空列表、运行中拒绝、并发重放。独立随机PG测试后已DROP。Runtime原Go包测试通过；后续新增中央反例另列，不混为整体验收通过。
- 新 `coordinator_r15k_integration_test.go` 启动**实际Policy二进制/HTTP与随机PG，调用实际Runtime控制器**；Coder/Kube是明确合成协议。五场景：已删实例经两次扫描释放、失败LIST保留、上游503恢复重试 **3过**；真实生产者对象识别、成功释放后同工作区新代次 **2失败**。不是用假的Policy handler直接返回true。进程全部回收，测试库DROP。
- W1实际OCI只读复验：manifest `sha256:993d131125cc675873b3e0a78244bad9d1dafcc8e26b229a63d2cd162f84edb6`，其949a…是config/image ID。仅检查小manifest/config及运行，不重做整包SHA。
- 用私有Buildah store、普通用户user/network namespace、runc真实readonly root和空可写Home，按实际工作区模板命令/NSS setup分别以UID10000和10001运行：Python3.13.5、VSCode4.145.2、Jupyter4.6.6、Codex0.170.0、Claude2.1.327、dsh0.2.2-rc.1及venv均exit0。根挂载只读标记由容器内statvfs独立检查；无模型调用/凭据/外网。临时容器均移除。这不等于IDE网页、真实NFS状态或GPU已验收。

## 原W3仍需一次修复的三项

1. 扫描只读取metadata.labels的lab workspace标签；当前真实Deployment顶层是app/workspace，可信lab标签在spec.template.metadata。联合测试中仍有Deployment，却错误退账。
2. NeverCreatedReleased在判断实例换代之前就continue；第一代已正常退账后，同workspace第二代不再尝试退账。
3. 真实CPU实验又遇到原生Pod默认字段兼容：Kubernetes为Pod补的not-ready/unreachable Exists+NoExecute+300秒被Go blanket Exists禁止。中央 `coordinator_r15k_native_test.go` 正例失败，通配/控制面/无限/错误effect/超长五个负例仍拒绝；要只加明确命名且有界例外，不能关准入或改集群默认插件。

第3项现场证明：同集群Runtime Deployment只有显式控制节点NoSchedule容忍项，实际Pod额外出现两个标准300秒NoExecute项；CPU ReplicaSet事件在`spec.tolerations[0/1]`报wildcard。Go的cheap/final都经同一个StaticViolations，修复需保持一致；当前两项CEL静态策略没有此toleration限制，无需为此换CA/关策略。

## CPU现场实际进度与清理

未部署有已知问题的新Runtime，保留当前已验收的7266cc33…镜像及原Policy。通过受控官方维护会话上传当前源码模板，关联原模板68050cc3…57fd创建 `cpu-r15k-1`，官方导入succeeded后切换活动版本为 **f9f1d78d-eea4-403c-bd98-9dee5cd34205**；没有创建同名替身模板或重做账号。真实成员OIDC登录成功。

在预算仍足够的情况下临时开放CPU，新workspace **4bfeb1f2-27d4-4dc9-a650-e25417c34777**，build **960cc30d-db9d-4ad7-9fbb-880962fe0620**。helper/Policy登记预留成功、Deployment与ReplicaSet真实创建成功，但Pod被默认容忍项误拒，**没有Pod/Running/实际Home写入/终端成功**。

CPU已再次暂停。普通成员取消构建403（模板当前没有允许成员取消）；受控maintenance owner官方cancel200，构建随后failed。等待过程中只删除了已核对namespace/owner/workspace标签且记录UID的本次阻塞Deployment，使用既有provisioner身份权限，保留所有卷/文件；之后正式成员API stop succeeded、delete succeeded、GET410。Deployment/ReplicaSet/Pod/Service最终均0。没有改Template取消权限、用户角色、公共OIDC或SQL强改账本。

目前成员有两条未产生Pod的RESERVED：旧0c89798c…和本次4bfeb1f2…，各2CPU/4GiB/1workspace，合计 **4CPU/8GiB/2workspace待释放，used=0**。预算上限未改；等通过的Policy+修订Runtime走正常证明路径统一释放，不假填Pod UID或伪造归零。

14PV/14PVC的UID/spec/Bound逐项保持，两Home行/100GiB与原budget整行不变，三个存储unit active。原Runtime/Policy image未换，网关/证书/旧退役服务不动。成员临时会话官方logout并删token文件，维护会话/进程已清理。

## 镜像剩余小项与并行安排

W1镜像本体的上述运行检查通过，构建入口却仍检查不存在的offline/agents/bin/codex；实际可执行在node_modules/.bin，原工作树原样运行build.sh exit2 `incomplete agents closure`。此外原任务的Codex共享Home可变数据库/锁隔离仍未实现。只交原W1修入口/状态，不重下大包、不重复已过版本smoke；实际模板覆盖entrypoint，状态wrapper需被真正工具调用消费。

原W2 CPU修订通过，直接继续GPU可执行契约/后端；原W3一次修三项关键路径。三份提示词可同步发，W3不等W1/W2后续功能，W4待统筹验收既有管理页和W2 GPU字段。见 [ROUND15K](../coordination/workers/ROUND15K.md)。不新增worker，当前不请用户重复终端导入；待修正通过后再准备统一操作包。

本机证据 `target/review-r15k/`（policy-target.log、joint-chain.log、native-tests.log、readonly-summary.json与smoke）；现场证据 `target/prepare-cpu-r15k/evidence/`。worker仅消费明确脱敏证据，不读取private或真实凭据。
