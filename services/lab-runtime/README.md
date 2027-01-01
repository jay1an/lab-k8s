# Lab Runtime

Runtime 把 [Policy](../lab-policy/README.md) 的期望状态落实到 Kubernetes，再把实际观测结果传回 Policy。查问题时先分清三个阶段。服务端是否接受，集群是否已经执行，执行结果是否已确认。

## 从一次调和开始

从[主程序](cmd/lab-runtime/)进入，[主实例租约](internal/leader/)决定哪个实例可以写。读 [controller.go](internal/controller/controller.go) 的 `Run`、`Reconcile` 和 `reconcileUser`，再按下表跟踪具体资源。

| 场景 | 对应的代码 |
| --- | --- |
| 接收期望状态 | [内部协议](internal/policy/contract.go) · [响应大小和解析](internal/policy/client.go) · [快照校验](internal/policy/validation.go) · [工作区资源解析](internal/policy/workspace.go)。保留旧资源字段和嵌套 `spec` 的兼容性 |
| 确定哪个账号受管 | 在 `controller.go` 检查显式范围。既有试点与新生范围分别判断。新生开通只扩展基础管理范围 |
| 更新命名空间和配额 | [生成对象](internal/controller/projection.go) · [配额](internal/project/quota.go) · [网络策略](internal/project/network.go) · [卷](internal/project/volumes.go) · [保留首次时间](internal/controller/namespace.go) · [目标资源](internal/desired/) |
| 个人盘创建与初始化 | [领取任务](internal/controller/home_task.go) → [初始化 Pod](internal/controller/home_init.go) → [核对结果](internal/controller/home_init_observation.go) |
| 备份和实验文件 | [Longhorn 日备分组](internal/controller/home_recurring.go) · [备份回报](internal/homebackup/) · [交换卷](internal/exchangevolume/) · [DAV 服务](internal/controller/exchange_dav.go) · [回收](internal/offboard/) |
| 网盘查看个人项目和结果 | [固定发布清单](internal/davrelease/) · [准入与卷归属](internal/admission/dav_home.go) · [旧副本回收](internal/admission/dav_history.go) · [逐人维护](../../scripts/operations/r76/README.md) |
| 工作区创建 | [请求分流](internal/admission/handler.go) → [身份和实例](internal/admission/binding.go) → [工作区审查](internal/admission/workspace_review.go) → [判定](internal/decision/) |
| 手动备份 | [领取和租约到期](internal/controller/home_backup.go) → [当前盘身份](internal/homebackup/binding.go) → [创建或复核原备份](internal/homebackup/manual.go) |
| 停机后仍有预留 | [集群分页](internal/kube/list.go) · [完整资源清单](internal/controller/inventory.go) · [清单异常与恢复用例](internal/controller/observation_scan_test.go) |
| 个人盘位置过期 | [按副本核对实际节点](internal/homebackup/locations.go) · [只读授权](../../scripts/operations/r71/location_access.py) · [位置与备份分开巡检](../../scripts/operations/lab_health/home_receipts.sql) |
| 扩容后回执没有更新 | [日备识别](internal/homebackup/daily.go) · [新旧容量混合用例](internal/homebackup/expansion_test.go) · [只读重放](../../scripts/review/live_daily.py) |
| 独立项目目录 | [项目卷准入](internal/admission/dav_projects.go) · [固定清单](internal/davrelease/projects.json) · [开通顺序](../../docs/operations/OPERATOR.md) |
| GPU 使用时间 | [工作区应用容器](internal/controller/gpu_interval.go)和[训练容器](internal/training/observation.go)只上报经核实的运行区间。查[积分规则](../../docs/design/GPU-CREDITS.md)和[证据格式](../../contracts/runtime-evidence.v1.1.schema.json) |
| 单机双卡 | [允许的型号与训练镜像](internal/training/hardware.go) · [训练硬件契约](../../contracts/training-hardware.md) · [PyTorch DDP 样例](../../services/lab-runtime/internal/training/examples/train_ddp.py) |
| 独立训练 | [任务控制器](internal/training/controller.go) → [校验](internal/training/validate.go) → [存储](internal/training/storage.go) → [Job](internal/training/job.go) → [容器内执行](internal/training/runner.py) |

### 工作区观测会跳过哪些读取

每轮都从 Kubernetes 读取 Pod，按当前身份、请求量和运行状态向 Policy 上报。上次完整检查距今不足 30 秒，受管空间、Pod UID 和资源版本均未变化，且每个工作区只有一个已确认运行的 Pod 时，[心跳检查](internal/controller/inventory_heartbeat.go)可省略六类控制器的全局列举。没有工作区和待处理记录的空集合也适用。心跳不会延长这 30 秒的期限。

出现训练 Pod、替换或删除、未确认的实例、清单读取失败、回执不完整、控制器重新取得领导权等情况时，重新读取完整清单。判断工作区消失、退还额度、清理观测记录和调整磁盘保温均要求本轮完整检查。控制器统计中的 `full_inventories` 与 `pod_heartbeats` 分别记录成功的完整轮次和简化轮次。

### 为什么控制器还会下发相同的配置

每轮都读取 Policy，检查命名空间版本、磁盘绑定、挂载和停用状态。[配置核对](internal/controller/projections.go)对上次完整下发成功的用户，按对象的资源类型、名字、命名空间保存写入响应的 UID、版本与请求内容摘要。命名空间核对见下文，其他六类配置[按类型核对当前版本](internal/kube/versions.go)。只有三者都不变时才省去写入。版本只比相等，不作大小比较。

每两秒核对一轮。对至少两名上轮已确认、仍活跃且状态稳定的用户，[命名空间核对](internal/controller/namespace_reads.go)按管理标签合并查询。逐项匹配所有者、修订号、UID 和资源版本。新授权、停用、版本改变等情况逐人检查。批量结果不能直接用于写入，首次写入前还会按名称核对当前对象。

[个人额外备份](internal/controller/home_recurring.go)关闭或仅手动执行时，可用本轮 Longhorn 命名空间内的完整清单确认没有待清理的计划。清单中仍存在的计划要按名称重读，核准所有者和 UID，删除时也带 UID。启用中的额外计划和[实验盘绑定](internal/exchangevolume/verify.go)照常逐个检查。个人盘与实验盘的公共日备不受影响。

上述可选清单共用每轮一秒的等待预算。失败时，命名空间和备份计划退回逐项查询。其他六类配置的版本列表缺失、截断、超时或权限不足时，该类型照常写入。新进程首次运行、退出管理后重新加入或某位用户上次未完整应用时，重新下发。`NamespaceStatus.Applied` 包含核对成功的对象数，控制器内部另计实际写入和复用次数。核对总请求数用[值班手册](../../docs/operations/RUNBOOK.md#api-偶发超时或集群短时卡顿)。

配置回报和工作负载清单分开处理。[配置回报](internal/controller/namespace_reports.go)对已确认、仍就绪且内容不变的用户每 30 秒发一次，遇到状态变化、确认不全或首次接管立即重报。Policy 的[期望状态](../lab-policy/internal/store/runtime_snapshot.go)来自同一次数据库快照。[回报接收](../lab-policy/internal/store/namespace_status.go)拒绝低版本覆盖新版本。同一版本允许先报告失败，再确认恢复。请勿将配置回报时间当作最近一次工作负载观测时间。

[租约](internal/leader/leader.go)只协调写入者，无法撤回已经发出的请求。续租失败会取消任务并等待本进程的任务退出。意外退出的任务要等下次取到租约才重启。增加常驻任务时，请在 [runLeaderLoops](cmd/lab-runtime/main.go) 一起取消和等待，阻塞操作须使用可取消的上下文。

实验盘的[调度说明](internal/admission/volume_scheduling.go)只允许 Longhorn 管理器修改指定注解。已撤权的卷也要核对原绑定与先前的创建代次，不能以更新调度说明为由恢复挂载。

### 个人盘初始化为什么也需要配额

[管理容器的资源定义](internal/project/management.go)同时供容器清单、最低资源要求和命名空间配额使用。每个 Longhorn 个人盘为创建及保留挂载共用一个 100 毫核、128 MiB 的管理名额。网盘文件服务另计一个，开通项目目录和实验盘时仍然只算一份。它们是平台能够启动管理容器所需的配额上限，空闲时不占用节点资源。学生可用的 CPU、内存和显卡仍以 Policy 为准。

检查零工作区额度时运行[初始化测试](internal/controller/home_budget_test.go)。改动容器清单或资源单位时，核对[共用资源计算](../resource-accounting/README.md)和准入规则。

### 工作区停止后何时退回额度

1. [读取实例](internal/controller/observe.go)从 Policy 和[本地记录](internal/controller/state.go)取回同一次启动的对象编号。老一轮启动的对象仍在时暂停判断。只收到部分回执时保留待确认记录。
2. [完整清单](internal/controller/inventory.go)和[实例判断](internal/controller/instances.go)通过[工作负载字段](internal/controller/pod_fields.go)核对命名空间、启动编号、预留编号和规格版本。同名替换认新编号。清点不全时不能判断实例已消失。还有运行实例、可能重建实例的控制器或无法归属的工作负载时，缺失计数归零。
3. [回收判断](internal/controller/release.go)默认连续两次完整清点通过才上报终止记录。Policy 的定时清理也会读取这些记录。对从未创建的工作区另行确认。工作区已消失时，收齐上报回执后才按实例编号确认释放。已列出的失败实例由 Policy 在核对其他实例后处理。

[测试](internal/controller/terminal_test.go)覆盖首次缺失、交替出现、查询失败、同名替换和本地状态丢失。排查时同时看控制器租约、完整清单、实例和服务端回报。

### 独立训练如何结束

[执行包](internal/training/runner.go)在进程启动时把随程序编译的 `lab_runner/*.py` 打包成同一条命令。控制器、准入校验和 `go run ./cmd/lab-training-review --runner` 共用这个入口。归档只在启动时短暂写入容器私有的 `/tmp`，导入后立即清除。不要在运行中从项目目录导入平台模块。

- [CPU 准备](internal/training/lab_runner/preparation.py)先检查[项目清单和摘要](internal/training/lab_runner/snapshot.py)、[断点](internal/training/lab_runner/checkpoints.py)、[脚本语法](internal/training/lab_runner/entrypoint.py)和[依赖](internal/training/lab_runner/dependencies.py)。文件访问统一走[目录描述符](internal/training/lab_runner/paths.py)。
- [训练启动](internal/training/lab_runner/launch.py)跟踪启动进程的结束和退出码。子进程继承输出管道时，读取已经写出的日志后结束本次运行。训练脚本应等待所有需要的子任务完成再退出。

[状态判断](internal/training/observation.go)同时检查 Pod 的最终状态和容器退出记录。准备成功还要核对项目副本摘要。失败的 Pod 可能没有容器退出码。即便退出码为零，也不能把失败的 Pod 当作训练成功。结果确定后，[控制器](internal/training/controller.go)还要按身份核对并确认工作负载已消失，才由 Policy 退回占用。参见[状态测试](internal/training/observation_test.go)和[运行器测试](../../scripts/review/r58/runner_test.py)。

### 如何核对一次停机

日常[毕业流程](../../scripts/operations/r79/worker.py)先核对空闲状态，提示管理员停好工作区和训练后再确认。这里的两个独立执行器各有开关，不要为办理毕业开启它们。

- [GPU 到期处理](internal/expiry/types.go)按最新额度核对是否续期或转为固定配额。只有仍需停机的目标才提交请求。
- [单人实验盘撤权](internal/offboard/offboard.go)先核对撤权代次、卷和准入状态，再清点工作区。仅在明确停用账号时才尝试暂停 Coder 身份。检查[账号结果](internal/offboard/account.go)和[工作区结果](internal/offboard/workspace.go)两项，旧挂载仍在时不能宣告停机完成。接收停机请求后先保存编号，恢复时按编号查询。保留未识别的对象供人工核查，禁止按名称猜测并删除。
- 两者共用[停机请求](internal/expiry/coder.go)。[Coder 2.38.7 的请求参数](https://github.com/coder/coder/blob/v2.38.7/codersdk/workspaces.go#L115-L136)没有“当前启动编号必须相同”的条件。发起前按本人、工作区、启动编号再读取一次，状态变化就跳过。读取和提交之间仍有竞争窗口，不要同时人工重启同一工作区。遇到超时或状态写入异常，先在 Coder 查最新构建，再核对实际挂载，不能直接重发停机请求。

### 维护时保留的行为

- 服务端确认的资源变化要生效。没有业务变化时不因本轮时间戳改变就反复写命名空间。
- 新个人盘只有在卷、初始化任务和身份都符合预期后才能就绪。加入已有日备分组和收到首份成功回执分别判断。备份设置异常单独报告。
- 训练项目可来自个人盘或实验盘。只读输入独立选择，支持个人盘、已授权的实验盘和公共库。准备阶段只挂本次需要的公共卷。训练阶段在 `/input` 只读挂载输入，项目内数据同时保留原相对位置。只有 `datasets` 和 `models` 可用 `.` 表示整个库。单脚本模式只复制选中的文件。改动时同步核对[运行器](internal/training/runner.py)、[卷挂载](internal/training/job.go)和[实机检查](../../scripts/review/live_gpu/nas_input.py)。
- 暂停新开通仍需继续管理已经接收的学生。退到不能识别新登记记录或备份分组的版本前，先执行[发布检查](../../scripts/operations/README.md)。

## 本地验证

从仓库根目录执行。Runtime 的 Go 版本见 [go.mod](go.mod)，联合检查使用满足 Policy 要求的 Go 工具链。

```bash
python3 -IBu scripts/review/check.py --only runtime student --race
```

`runtime` 执行代码检查、Go 测试和[训练运行器的 Python 测试](../../scripts/review/r58/runner_test.py)。`student` 还会用临时数据库和两个组件的实际代码检查开通、存储回执、CPU 工作区启停和跨进程恢复。模拟的集群无法证明物理 GPU、网络和挂载可用。现场记录见 [R72 训练验收](../../docs/reports/COORDINATOR-R72-REVIEW.md)和 [R71 工作区验收](../../docs/reports/COORDINATOR-R71-REVIEW.md)，早期实现见[初版 README](README-INITIAL.md)。
