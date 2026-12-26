# 独立训练的显卡与环境

适用于 [GPU 任务](../web/lab-portal/src/components/TrainingForm.tsx)。交互式 Coder 工作区走模板接口，两条路径共享账号额度和物理容量。以下路径相对于 `/api/v2/lab/platform`。旧的门户和资源快照契约保持原样。

## 排队与可用余量

`profiles[].slots` 给出同一台机器上能同时提供的整卡、整核和整 GiB 的组合，字段分别是 `cards`、`cpu` 和 `memory_gib`。按表单最大值截断，合并相同组合，不给出机器或用户标识。不可加总不同组合。空数组表示当前无可用组合，`null` 表示尚无有效观测。兼容旧版缺少该字段的响应。

`queued_at` 只出现在已准备好、正在排队的任务上。账号额度不足、等待资源观测、显卡不足、空卡分散、同机 CPU 或内存不足会分别显示。实际分配在锁定库存后复核，优先使用剩余显卡较少的节点，给双卡任务留出整机。单次训练授权在获取显卡时开始计时，已取消的运行任务在核实退出后才释放。

## 示例任务

当 `GET /training/capabilities` 返回的 `examples` 包含 `linear` 时，门户可通过普通训练接口提交下面的示例。仅支持以下两种固定组合。旧账号仍须有对应额度或授权。

| 显卡数 | `script` | `launcher` |
| --- | --- | --- |
| 1 | `train.py` | `python` |
| 2 | `train_ddp.py` | `torchrun` |

两者均使用 `project_source: example`、`project: linear`、空 `args`、`cpu: 1`、`memory_gib: 2`、`minutes: 5`。不得提供输入目录或安装依赖。型号和训练环境仍经普通硬件校验。Policy 和 Runtime 独立复核，后者在准备阶段从构建时嵌入的[源码](../services/lab-runtime/internal/training/examples/)生成脚本，复用同一份项目准备、摘要校验、调度及回收流程。示例不挂载公共库和实验盘。任务副本属于本人的个人盘。

## 选择

1. `GET /training/capabilities` 沿用 `enabled`、`gpu_count`（默认 1）、`gpu_type`、`max_active`、`max_minutes` 和 `exchange`。有权限且功能已启用时另含 `profiles` 和 `launchers`。没有扩展字段时只发送原来的单卡请求。
2. 每个配置描述一个实测的型号、资源池和镜像组合。`max_cards` 是单任务允许申请的上限，`visible_memory_mib` 是每张卡可见的总显存。`available` 是该配置当前可用的卡数，`max_free_on_node` 是其中一台机器上可分配给单个任务的最大张数。空值表示观测不足。不同配置可能共用同一组物理卡，不能累加。容量会变化，提交不预留卡。
3. `GET /resources/snapshot` 请求携带 `X-Lab-GPU-Details: 1` 时，`nodes[].gpu_devices[].details` 可提供 `driver`、`driver_cuda`、`compute_capability`、`temperature_c`、`power_w` 和 `power_limit_w`。缺测时允许省略。只在采样有效时展示。驱动报告的 CUDA 支持上限和任务镜像的 CUDA 版本分开记录。

## 提交与复用

`POST /training/jobs` 使用原有登录、CSRF 和 UUID 幂等键。以下请求假定个人盘已有 `projects/demo/train_ddp.py`。

```json
{
  "project": "projects/demo",
  "script": "train_ddp.py",
  "args": [],
  "cpu": 1,
  "memory_gib": 2,
  "minutes": 10,
  "requirements": false,
  "gpu_tier": "standard",
  "gpu_type_id": "tesla-t4-16gb",
  "gpu_count": 2,
  "environment": "pytorch-2.7.1-cu128",
  "launcher": "torchrun"
}
```

- 省略 `gpu_type_id` 由系统在指定资源池和环境中自动选型号。可设置 `min_gpu_memory_gib`，按单卡可见显存过滤。两张各 15 GiB 的卡无法满足每卡 16 GiB 的条件。
- 门户选多卡须明确启动方式。`python` 只启动一次。`torchrun` 只用于多卡，每卡一个进程，同一 Pod 内通信。旧调用默认启动一次。不能在请求中指定节点、物理编号、运行镜像、其他主机或自定义启动器。
- 复用任务时只恢复脚本、输入、参数和请求的硬件约束。新的任务重新调度。`placement` 由服务端填写，记录型号、镜像摘要、版本和节点观测。`confirmed` 为真表示已确认实际 Pod 的落点。旧单卡历史可无此字段。

## 从提交到回收

[Policy](../services/lab-policy/internal/store/training_dispatch.go) 在提交和派发时分别核对本人权限。每人最多一项活动任务。准备阶段只用 CPU 和内存。排队阶段可等待额度、显卡或单机组合。基础额度可加同资源池的一份有效 `tier_extra` 授权，不能叠加多份授权凑数。

[节点选择](../services/lab-policy/internal/store/training_nodes.go) 要求库存、分配和采集信息有效，驱动版本支持所选环境，算力匹配。扣除已派发但尚未出现在采样中的任务。先满足显卡、CPU 和内存要求，再优先填满已有负载的节点，尽量留下完整空闲机器。锁定型号行后读其他任务的占用。写入节点选择、额度和型号占用在同一个事务中。取消、超时和失败也要等实例退出确认后再释放。

[Runtime](../services/lab-runtime/internal/training/hardware.go) 独立校验允许的配置，创建一项整卡 Job。镜像、Pod 约束和通信范围均由平台决定。脚本启动前检查设备数及型号。[示例](../services/lab-runtime/internal/training/examples/train_ddp.py) 在不同进程划分样本、同步梯度，主进程保存模型。

## 新增型号或环境

- 先验证集群的整卡分配、资源池与节点标签、GPU 采集和镜像分发。当前调度仅使用单一型号的计算节点。
- 在目标节点验证实际设备、CUDA 库、框架版本、可见显存、双进程通信、只读输入、结果回读和退出释放。按实测值更新 [Policy 配置](../services/lab-policy/internal/model/training_hardware.go)和 [Runtime 允许列表](../services/lab-runtime/internal/training/hardware.go)。新增镜像还需调整 [Job 的固定镜像](../services/lab-runtime/internal/training/job.go)及相应准入规则，不能只改页面。
- 先让 Runtime 能执行新旧配置，再放开对应的 Policy 配置。门户根据已验证配置提供选择。环境变更保留独立标识和摘要。下线前等待旧任务结束，历史仍按原记录显示。
- 当前上限为同机两张。跨机训练需要联合分配多台机器、仅允许同一任务成员通信、各进程一致退出与完整回收。不能通过调大 `max_cards` 启用。
