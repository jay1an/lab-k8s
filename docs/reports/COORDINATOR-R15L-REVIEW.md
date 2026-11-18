# R15L：W5 独立验收的统筹复核

2026-11-18。输入为用户提供的 `docs/reports/W5-R15L.md`，保留原报告，不改写 worker 的历史结论。

## 接受范围

| 范围 | 统筹结论 | 依据和限制 |
| --- | --- | --- |
| CPU 无 Pod 退账及默认容忍项修复 | 接受本机候选，进入更新准备 | W5 实际 Runtime→Policy 进程/HTTP→随机 PG 五场景 5/5，官方协议 4/4；统筹读取原始日志并抽查原生容忍项及五项观察/退账回归，均 exit 0。不是现场生命周期通过。 |
| r15k 新工具镜像 | 接受已记录的 CLI/只读根检查；暂不接入模板 | W5 自有 store 中 config `a72ab3cd…`，UID10000/10001 的工具/wrapper实跑均 exit 0；Claude/dsh/JupyterLab 单独记录为 UID10000 exit 0。缺模板 `LAB_WORKSPACE_ID`，实际 Agent 启动、NFS、IDE仍未验收。 |
| GPU 类型链 | 不批准启用，仍留 W2 分支 | 类型库存预留/释放未实现，type_id 尚未转为可信节点选择。该结论由 W2 自述与源码核对支持；W5 当前 GPU 失败测试不构成超卖复现，见下。 |

CPU QA 使用 `543efb8`，现有标签 `coordination-round15k-qa-v1` 指向 `d39658a`，两者差异只有四个协调/状态文档，产品源码一致。当前标签真实存在，F1 不作为阻塞；不推断 W5 当时看到的 ref 状态。W2 GPU 报告确在其工作树，路径已在新提示词写为绝对路径。

## 必须纠正的验收判断

1. **申请不等于预留。** W5 `TestW5GPUCapacityIsReadNotReserved` 只调用两次公开 `/requests`，得到待审批申请 201；没有 approve、`/internal/v1/workspaces/admit`、reservation 或 binding。两份申请均成功本身合理，不能称为两用户已经占用同一张卡，也不能要求第二份申请必拒。该测试先不合入中央。交 W5 补真实准入/预留层并发及释放证据，W2 修每类型库存不依赖这个错误判据。
2. **区分镜像代次。** 统筹 R15K 的 `993d1311…`/`949a…` 运行证据对应旧 r15j OCI；只证明旧版工具运行。W5 本轮才补上 r15k wrapper 镜像的只读根实跑，后续引用以本次结果为准。原报告追加澄清，不篡改历史。
3. **测试层次。** W5 工具脚本直接运行 `/bin/sh`，不是完整 NSS/CA setup→Coder Agent→IDE 启动；缺失/非法 ID 与锁竞争的实际退出码由日志人工核对，脚本未逐项 assert 期望值。接受这些已观察结果，不称为全启动验收。后续仅补新接入场景，不重复整个大镜像测试。
4. **现场边界。** W5 报告自行执行了 `kubectl get`，超出提示词“不使用kubectl/真实集群”的范围。没有证据显示现场写，但今后 W5 连只读现场查询也不做；由统筹给脱敏快照。原报告的现场摘要不代替统筹本轮现场检查。

## 缺陷与顺序

- 原 W3：立即补可信 `LAB_WORKSPACE_ID=data.coder_workspace.current.id`，不开放用户填写或从用户名推导；另补 CronJob `spec.jobTemplate.spec.template.metadata.labels` 识别及不可归属对象可观测性。当前 CPU 模板不使用 CronJob，后者不追溯否定已通过 CPU 候选。
- 原 W2：立即在自己的 GPU 增量上做每类型原子预留/释放；明确申请/Grant仅授权、实际 admit 才占卡。先交可信调度 selector/显存/type_id 的可执行契约，供 W3 消费，不要求 W3 等全部后端测试。
- 原 W5：立即更正申请与预留的判据，并把三个安全边界保留为回归；库存修订提交后才执行新的预留并发/释放复验。CronJob 当前局限测试不能永久断言错误归属行为为正确。
- 统筹：CPU 更新准备不等 GPU。只更新必要的 Policy/Runtime，迁移前备份并核对保留现有预算/Home/账本；更新后通过正常链回收两条无 Pod 预留，再做真实 CPU 创建、Home写入、停止释放、重建与删除保数据。需要节点导入的 sudo 仍由用户终端执行。

原 W1/W4 本轮不重派已完成工作；W4 已交管理页仍待单独集成验收。GPU 字段 UI/调度后续按新契约联调。具体提示词及先后关系见 `docs/coordination/workers/ROUND15M.md`。

## 复核证据

- W5 原始日志：`/home/jay1an/coder/target-r15l/w5/logs/{integration,policy-r15h,unit-boundary,gpu-capacity-gap}.log`。
- 新镜像：`/home/jay1an/coder/target-r15l/w5/ro/work/` 的 tools-u10000/tools-u10001/agents-u10000 result、log 和 spec。
- 统筹定点复测：`go test -count=1 -run 'TestCoordinatorR15KNative|TestCoordinatorR15KNativeException' ./internal/admission`；controller 的 UID观察、LIST失败、重复missing、模板标签、释放后换代五项回归，均 exit 0；无需重复已由 W5 跑过的完整矩阵。

本轮没有 root、镜像导入、集群/真实库写、模板发布、下载或网关修改；没有把测试通过写成已上线。CPU暂停、两条预留4CPU/8GiB/2ws、Home及预算为此前现场状态，本轮未重新查询。
