# Lab Runtime

Runtime 把 [Policy](../lab-policy/README.md) 的期望状态落实到 Kubernetes，再把实际观测结果传回 Policy。查问题时先分清三个阶段。服务端是否接受，集群是否已经执行，执行结果是否已确认。

## 从一次调和开始

从[主程序](cmd/lab-runtime/)进入，[主实例租约](internal/leader/)决定哪个实例可以写。读 [controller.go](internal/controller/controller.go) 的 `Run`、`Reconcile` 和 `reconcileUser`，再按下表跟踪具体资源。

| 场景 | 对应的代码 |
| --- | --- |
| 接收期望状态 | [内部协议](internal/policy/contract.go)与[工作区资源解析](internal/policy/workspace.go)。保留旧资源字段和嵌套 `spec` 的兼容性 |
| 确定哪个账号受管 | 在 `controller.go` 检查显式范围。既有试点与新生范围分别判断。新生开通只扩展基础管理范围 |
| 更新命名空间和配额 | [生成对象](internal/controller/projection.go) · [保留首次时间](internal/controller/namespace.go) · [目标资源](internal/desired/) |
| 个人盘创建与初始化 | [领取任务](internal/controller/home_task.go) → [初始化 Pod](internal/controller/home_init.go) → [核对结果](internal/controller/home_init_observation.go) |
| 备份和实验文件 | [Longhorn 日备分组](internal/controller/home_recurring.go) · [备份回报](internal/homebackup/) · [交换卷](internal/exchangevolume/) · [DAV 服务](internal/controller/exchange_dav.go) · [回收](internal/offboard/) |
| 网盘查看个人项目和结果 | [固定发布清单](internal/davrelease/) · [准入与卷归属](internal/admission/dav_home.go) · [旧副本回收](internal/admission/dav_history.go) · [逐人维护](../../scripts/operations/r76/README.md) |
| 工作区创建 | [准入](internal/admission/) · [判定](internal/decision/) · [集群访问](internal/kube/) |
| 单机双卡 | [允许的型号与训练镜像](internal/training/hardware.go) · [训练硬件契约](../../contracts/training-hardware.md) · [PyTorch DDP 样例](../../services/lab-runtime/internal/training/examples/train_ddp.py) |
| 独立训练 | [任务控制器](internal/training/controller.go) → [校验](internal/training/validate.go) → [存储](internal/training/storage.go) → [Job](internal/training/job.go) → [容器内执行](internal/training/runner.py) |

### 工作区已经停了，为什么还在占额度

1. [inventory.go](internal/controller/inventory.go) 收集完整工作负载清单。某种清单读取失败时，不能把没读到当作不存在。
2. [instances.go](internal/controller/instances.go) 识别同一工作区的不同实例，[pod_fields.go](internal/controller/pod_fields.go) 解出身份与资源。新旧实例交替时不能只看名称。
3. [observe.go](internal/controller/observe.go) 组织回报，[state.go](internal/controller/state.go) 保存跨进程状态。只收到部分确认时保留待确认的记录。
4. [release.go](internal/controller/release.go) 区分曾运行的实例和从未创建的实例。前者要跨多轮成功观测确认消失，再由 Policy 核对并释放。排查时同时看控制器租约、完整清单、实例和服务端回报。

### 维护时保留的行为

- 服务端确认的资源变化要生效。没有业务变化时不因本轮时间戳改变就反复写命名空间。
- 新个人盘只有在卷、初始化任务和身份都符合预期后才能就绪。加入已有日备分组和收到首份成功回执分别判断。备份设置异常单独报告。
- 只读训练输入可来自个人盘或已授权的交换盘。项目内输入保留原相对位置，另提供 `/input`。不要复制整个数据目录或向训练容器公开其他人的卷。
- 暂停新开通仍需继续管理已经接收的学生。退到不能识别新登记记录或备份分组的版本前，先执行[发布检查](../../scripts/operations/README.md)。

## 本地验证

从仓库根目录执行。Runtime 的 Go 版本见 [go.mod](go.mod)，联合检查使用满足 Policy 要求的 Go 工具链。

```bash
python3 -IBu scripts/review/check.py --only runtime student --race
```

`runtime` 执行代码检查、Go 测试和[训练运行器的 Python 测试](../../scripts/review/r58/runner_test.py)。`student` 还会用临时数据库和两个组件的实际代码检查开通、存储回执、CPU 工作区启停和跨进程恢复。模拟的集群无法证明物理 GPU、网络和挂载可用。现场记录见 [R72 训练验收](../../docs/reports/COORDINATOR-R72-REVIEW.md)和 [R71 工作区验收](../../docs/reports/COORDINATOR-R71-REVIEW.md)，早期实现见[初版 README](README-INITIAL.md)。
