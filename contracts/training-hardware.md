# 独立训练的显卡与环境

适用于 [GPU 任务](../web/lab-portal/src/components/TrainingForm.tsx)。交互式 Coder 工作区走模板接口，两条路径共享账号额度和物理容量。以下路径相对于 `/api/v2/lab/platform`。旧的门户和资源快照契约保持原样。

## 排队与可用余量

`profiles[].slots` 给出同一台机器上能同时提供的整卡、整核和整 GiB 的组合，字段分别是 `cards`、`cpu` 和 `memory_gib`。按表单最大值截断，合并相同组合，不给出机器或用户标识。不可加总不同组合。空数组表示当前无可用组合，`null` 表示尚无有效观测。兼容旧版缺少该字段的响应。

`queued_at` 只出现在已准备好、正在排队的任务上。账号额度不足、等待资源观测、显卡不足、空卡分散、同机 CPU 或内存不足会分别显示。实际分配在锁定库存后复核，优先使用剩余显卡较少的节点，给双卡任务留出整机。单次训练授权在获取显卡时开始计时，已取消的运行任务在核实退出后才释放。

排队期间，`queue_expires_at` 是提交时间加 24 小时，和[派发判断](../services/lab-policy/internal/store/training_dispatch.go)共用计算方法。指定单次授权的详情另列 `approval_expires_at`。授权到期前尚未派发，不会消耗次数。下一轮派发时会重新校验常规额度与授权。

[详情查询](../services/lab-policy/internal/store/training_wait.go)复用库存、预留和相同的放置规则。仅在硬件选项唯一、观测有效且与上次等待原因一致时给出 `queue_shortfall`。先在每台机器上分别计算需要补足的整卡、整核和整 GiB，再按组求和。已预留的卡计入总量约束。若有多组，按缺卡、缺核、缺内存依次选缺口最小的一组。该数字描述当前资源情况，不承诺启动顺序或时间。列表不重复读取库存。

边界使用同一份能力清单。按资源池取所有可单机执行的张数和已验收双机组合的总张数，去重排序。管理员可减少批准张数，但须选其中可执行的一项。例如当前 T4 池允许 1、2、4 张，不可批 3 张。瞬时占用只影响排队，不改变硬件支持的组合。

## 示例任务

当 `GET /training/capabilities` 返回的 `examples` 包含 `linear` 时，门户可通过普通训练接口提交下面的示例。双机示例还要求当前环境有已验证的节点组合。旧账号仍须有对应额度或授权。

| 总卡数 | `node_count` | `script` | `launcher` | CPU 总核数 | 内存总量 |
| --- | --- | --- | --- | --- | --- |
| 1 | 省略 | `train.py` | `python` | 1 | 2 GiB |
| 2 | 省略 | `train_ddp.py` | `torchrun` | 1 | 2 GiB |
| 4 | 2 | `train_ddp.py` | `torchrun` | 2 | 4 GiB |

全部使用 `project_source: example`、`project: linear`、空 `args`、`minutes: 5`。不得提供输入目录或安装依赖。型号和训练环境仍经普通硬件校验。Policy 和 Runtime 独立复核，后者在准备阶段从构建时嵌入的[源码](../services/lab-runtime/internal/training/examples/)生成脚本，复用同一份项目准备、摘要校验、调度及回收流程。示例不挂载公共库和实验盘。任务副本属于本人的个人盘。

门户另提供[分片训练脚本](../web/lab-portal/src/examples/train_fsdp.py)下载。该文件由学生放入个人目录，走普通项目提交与检查流程。`examples` 仍只声明后端内置的线性示例。双机自定义任务首次选卡时，门户优先按每进程 2 GiB 建议系统内存，受账号上限、两台均分规则和原有手动配置约束。实际派发始终核对提交值。

## 选择

1. `GET /training/capabilities` 沿用 `enabled`、`gpu_count`（默认 1）、`gpu_type`、`max_active`、`max_minutes` 和 `exchange`。有权限且功能已启用时另含 `profiles` 和 `launchers`。没有扩展字段时只发送原来的单卡请求。
2. 每个配置描述一个实测的型号、资源池和镜像组合。`max_cards` 是单机允许申请的上限，`visible_memory_mib` 是每张卡可见的总显存。`available` 是该配置当前可用的卡数，`max_free_on_node` 是其中一台机器上可分配给单个任务的最大张数。空值表示观测不足。不同配置可能共用同一组物理卡，不能累加。容量会变化，提交不预留卡。
3. `GET /resources/snapshot` 请求携带 `X-Lab-GPU-Details: 1` 时，`nodes[].gpu_devices[].details` 可提供 `driver`、`driver_cuda`、`compute_capability`、`temperature_c`、`power_w` 和 `power_limit_w`。缺测时允许省略。只在采样有效时展示。驱动报告的 CUDA 支持上限和任务镜像的 CUDA 版本分开记录。

## 双机组合

双机任务详情可返回 `node_logs`，依次给出主机和另一台机器的 `node` 与 `log_tail`。两段分别从各自的任务记录读取，不解析用户输出中的标题。历史列表不含日志。`log_tail` 仍提供合并视图。门户可折叠重复的主机名查询提示，复制时保留原始输出。

`profiles[].pairs` 给出该环境已验收的双机组合。每项的 `cards` 是两机总卡数，每个 `slots` 条目是当下能一次分配的 CPU 核数、内存和显卡总量。空数组表示该组合要等待。配置缺失或型号、驱动、采集状态无法核实时不提供该组合。单机上限两张、双机提供四张时，申请只提供 1、2、4 张。

使用普通任务入口，传 `node_count=2`、`gpu_count=4` 和 `launcher=torchrun`。CPU 和内存是总量，须能均分，每台最低 1 核和 2 GiB。未传 `node_count` 时按单机处理。双机模式的训练脚本从 `LOCAL_RANK` 选择设备，按全局 `RANK` 划分样本，仅全局进程 0 写共享模型。各机的标准输出分别写入 `console.log` 和 `console-peer.log`，详情页按节点合并展示。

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
- 门户选多卡须明确启动方式。`python` 只启动一次。`torchrun` 只用于多卡，每卡一个进程。双机由 Runtime 注入组内地址和进程编号。旧调用默认启动一次。不能在请求中指定节点、物理编号、运行镜像、其他主机或自定义启动器。
- 复用任务时只恢复脚本、输入、参数和请求的硬件约束。新的任务重新调度。`placement` 由服务端填写，记录型号、镜像摘要、版本和节点观测。`confirmed` 为真表示已确认实际 Pod 的落点。旧单卡历史可无此字段。

## 从历史任务继续训练

能力 `GET /training/capabilities` 的 `resume` 与原任务的 `can_resume` 同时为真时显示入口。前者表示服务支持，后者由服务端按当前可用的环境、执行记录和原命令计算。列表不遍历个人盘，不承诺断点仍在。继续训练仍走 `POST /training/jobs`，完整契约见 [OpenAPI](portal-training.v1.openapi.yaml)。在原请求基础上附加以下字段，按实际落点固定 `gpu_type_id` 和 `environment`，移除已使用的授权。

```json
{
  "resume": {
    "job_id": "00000000-0000-4000-8000-000000000001",
    "argument": "--resume",
    "path": "outputs/last.ckpt"
  }
}
```

- [Policy](../services/lab-policy/internal/store/training_resume.go) 在提交事务内按当前用户、原任务、个人卷、UID 和授权代次匹配来源，双机还需要两台的落点回执。项目、脚本、参数、数据选择、依赖、卡数、机器数、启动器和镜像不得变化。仅普通项目可调 CPU、内存和时限。单次授权重新核发，常规额度重新计入，幂等重试保留同一任务。
- [Runtime](../services/lab-runtime/internal/training/lab_runner/checkpoints.py) 的 CPU 阶段打开本人 `LabRuns/<原任务>/project`。`path` 相对该目录，省略时按[查找规则](../docs/STUDENT.md#继续训练)选一个断点。单文件按字节求 SHA-256。[三层选择用例](../services/training-hardware/resume/testdata/selection.json)覆盖编号分片和 `checkpoint-N` 内的标准状态与权重文件。这些文件不能单独传入，须选择完整目录。`checkpoint-N` 是扁平的 Trainer 目录，至少有 `trainer_state.json`、`optimizer.pt`、`scheduler.pt` 和权重文件。分片权重按基础文件名和扩展名分别检查。每组都须有对应的 `.index.json`、相同的总片数和从 1 开始的完整连续编号，不能与同名整份权重混用。按文件名排序，依次对 UTF-8 文件名、单字节零和 32 字节原始文件摘要拼接求 SHA-256。只校验文件形态和内容一致性，不加载模型、不解包、不判断进度是否正确。
- `.lab-project` 是任务根的原始项目路径清单，只做过滤。清单按字典顺序深度优先、UTF-8 编码、零字节分隔。自动查找先排除清单中的输入文件和目录，再比较候选步数。没有清单时从原项目路径重新构建，核对摘要后用重建的清单排除输入。无法在内存上限内重建清单时须手选，不能猜测。按原先的代码和依赖摘要核对，依赖复用原任务的 `packages`，不重新解析网络包源。外部输入只保留授权和路径，不冻结外部数据。迁移前的内置示例只保存权重，不支持续训。
- 控制器只接受准备容器终止消息中的项目摘要与 `checkpoint` 回执。未通过时不派发 GPU。训练时每台仅增加所选断点到 `/resume/<文件或目录名>` 的只读挂载，各自复验摘要。`/input` 保留原选择，输出另起 `LabRuns/<新任务>`。不向两个训练容器暴露整个旧任务目录。
- 启动器总是设置 `LAB_RESUME_CHECKPOINT`、`LAB_RESUME_JOB_ID`、`LAB_RESUME_SHA256`。`argument=env` 只传环境变量，其余允许值将选项和绝对路径作为独立参数附加到原命令。仅脚本能决定如何恢复模型、优化器、调度器和采样位置，进程成功退出不能证明数值延续。详情中的校验值证明使用的断点身份。`再次运行` 刻意去掉 `resume`，保留原有从头运行的语义。

## 文件管理与启动方式

`file_state` 是本人历史和详情里的提示。`prepared` 表示准备阶段已经创建项目副本，`possible` 表示准备中断可能留有文件。这两种情况可以在任务结束后检查目录，不表示已经有训练结果。`in_use` 表示同一账号还有未结束的任务引用这个目录，门户保留查看入口，暂时收起整理和重复续训。工作区的实际写入权限不变。字段省略时按原有启动和结束观测判断。`can_resume` 仍表示历史配置是否符合续训条件。

`torchrun` 是启动方式，无法据此判断任意脚本采用 DDP 还是 FSDP。复制基础命令不携带平台为本次运行挂载的断点、环境变量和双机地址。

## 从提交到回收

[Policy](../services/lab-policy/internal/store/training_dispatch.go) 在提交和派发时分别核对本人权限。每人最多一项活动任务。准备阶段只用 CPU 和内存。排队阶段可等待额度、显卡或整组资源。常规额度不足时可使用一份覆盖全部张数和时长的训练授权。授权在实际派发时消费一次，不叠加另一份授权，不改变工作区额度。

[节点选择](../services/lab-policy/internal/store/training_nodes.go) 要求库存、分配和采集信息有效，驱动版本支持所选环境，算力匹配。扣除已派发但尚未出现在采样中的任务。先满足显卡、CPU 和内存要求，再优先填满已有负载的节点，尽量留下完整空闲机器。锁定型号行后读其他任务的占用。写入节点选择、额度和型号占用在同一个事务中。取消、超时和失败也要等实例退出确认后再释放。

[Runtime](../services/lab-runtime/internal/training/hardware.go) 独立校验允许的配置，为每台机器各创建一项整卡 Job。镜像、Pod 约束和通信范围均由平台决定。脚本启动前检查设备数及型号。[示例](../services/lab-runtime/internal/training/examples/train_ddp.py) 在不同进程划分样本、同步梯度，主进程保存模型。

双机只准备一次项目。调度器在一个事务里预留整组资源。两台机器分别登记 Job 和 Pod 身份，第二台只接受第一台已确认的 Pod 地址。临时网络规则只允许本人同一任务训练阶段的两个 Pod 互通 TCP，随主 Job 回收。两分钟内未能启动整组、任一成员失败、撤销或超时均停止整组。成功须两机分别确认。两机回收完成后才归还额度。每台实际运行的秒数乘以本机卡数，两台之和写入同一张模拟账单。空占提醒要求两台都有连续的低负载观测。

Runtime 处理脚本失败或内存不足时，可以在内部报告的 `peer_gpu` 字段带上同一批 Pod 观测中的另一台记录。Policy 只更新已绑定且尚未结束的同一段运行记录，校验规则见[模拟积分](../docs/design/GPU-CREDITS.md)。这个字段不能创建新任务、重绑节点或代替资源清退确认。

## 新增型号或环境

[训练清单](../services/training-hardware/catalog.json)是型号、环境、单任务卡数和镜像摘要的维护入口。Policy 与 Runtime 在各自的构建中嵌入同一份清单，各自校验。配置有误时检查和启动都会终止。清单顺序是自动选择的优先级。旧式请求不传硬件字段，固定走最初的 T4 单卡环境。保持原组合可用，避免改变历史账目。

[节点清单](../services/training-hardware/fleet.json)记录每台计算节点的 Kubernetes 名称、机型、物理卡数和是否承载 Longhorn 副本。仅增加算力时设 `storage: false`。这个清单用于巡检、准备账号、限定存储操作可用的节点。调度依据仍是节点标签、设备插件、实时采样和实际授权，登记节点不会替代设备接入。

1. 在候选机器上验证整卡分配与采集。每台只放同一型号，检查名称、显存、算力版本、驱动、节点标签、CPU 和内存。新机器若与已登记组合完全相同，不需要修改训练清单。核对节点、采集授权、镜像缓存和原有网络存储隔离后再准入。
2. 用候选镜像验证 Python、CUDA、PyTorch、cuDNN 和多进程通信，检查只读输入、结果下载、退出和回收。现有启动器要求 Linux amd64、`/opt/py313/bin/python` 和 `lab.local/gpu-dev@sha256:…`。先在所有可选机器上核验本地摘要。只允许本地镜像。
3. 增加新组合时，一行对应一种型号与一个环境。型号相同的物理参数须一致。环境相同的镜像和软件版本须一致，避免准备依赖和执行时混用。更换镜像要另设环境标识。调整原有条目之前先等受影响的任务退出。
4. 运行 `python3 -IBu scripts/review/check.py --only policy runtime --race`。除原有测试外，[隔离扩容测试](../scripts/review/local/expansion/__init__.py)临时加入虚构的八卡机型，验证审批、两机各空四卡继续等待、同机八卡分派、CPU 准备与训练镜像一致、伪造摘要被拒及取消后回收。同一组虚拟设备另测双机八卡。未经认证的驱动组合继续等待，恢复合格驱动后分别分配 4 张卡，验证主机与第二台的 Job。未执行真实八卡训练。
5. 节点有变化时更新节点清单，按[发布步骤](../scripts/operations/r79/README.md)准备并重新验收账号后台和 Runtime 的节点范围。新增计算节点不自动分配数据副本，也不会自动安装采集器。先在未开放调度的机器上核对镜像、设备、单机测试与采集权限。仍在使用的机器不可直接移出清单。
6. 先部署能执行新旧组合的 Runtime，再部署 Policy。开启训练硬件功能时，Policy [登记缺少的型号](../services/lab-policy/internal/store/training_catalog.go)，容量从未知开始。已停用型号保持停用，型号定义冲突会阻止发布。[发布检查](../scripts/operations/training_catalog.py)从两个固定提交核对训练组合和门户返回的各项参数。使用 `labctl.py doctor` 复查每台机器的卡数、型号、节点标签、镜像缓存、驱动和采样，确认工作区和存储初始化镜像在全部候选机器可用。核对资源页、任务表单与真实小任务后开放。回退时先关闭新提交并等队列清空，按相反顺序操作。

需要跨机时，先在空闲的同型号机器上运行[隔离检测](../scripts/operations/r278/probe.py)。下例指定两台现有 T4，新增型号时换成实际型号、环境、节点和每台使用的卡数。

```bash
python3 -IBu scripts/operations/r278/probe.py --model tesla-t4-16gb \
  --environment pytorch-2.7.1-cu128 --nodes lab-t4-01 lab-t4-02 --cards-per-node 2
```

两机的驱动、镜像中实际组件、可见卡数、双向连通和各进程求和通过后，核对结果里的 `Candidate only`。将通过验收的记录加入[双机清单](../services/training-hardware/pairs.json)，按第 6 步发布。更换驱动、镜像或节点要重新验证。脚本使用一次性命名空间，不挂载用户盘。不会自动授权。跨机仅支持同型号、相同卡数，整项任务最多 8 张。更新硬件清单不会提高账号额度或更改工作区模板。

## 交互式工作区换卡或扩容

[交互式模板清单](../services/lab-policy/internal/model/workspace_templates.json)供 Policy 和门户构建时读取。每项列出 Coder 模板名、资源池、整卡型号和卡数上限。独立训练的镜像组合、学生的授权额度分别管理。现网交互工作区最多使用同机两张 T4。独立任务另可使用双机四卡。

1. 加入同型号机器时，先核对[计算节点清单](../services/training-hardware/fleet.json)、采集、镜像和实际单机可分配量。型号和上限不变时，无需修改门户代码。允许手动选节点时，同步更新 Coder 模板的 `host` 选项，保留 `auto`。
2. 给新型号使用独立模板名。检查 [Coder 参数](../services/lab-policy/internal/workspacecatalog/parameters.go)和[发布检查](../scripts/operations/workspace_catalog.py)。CPU 不可声明显卡型号，标准 GPU 必须有唯一型号，卡数不得超过单台已登记机器的能力。工作区协议允许声明 1 至 16 张卡，实际选择还受镜像上限、账号剩余额度和同机可用卡数限制。新模板的 `legacy_cards` 设为 0，避免旧记录自动获得多卡能力。
3. 改动模板清单后，重新构建 Policy 和门户。先验证模板版本、环境选项与型号，再核对学生页面。已审核模板的参数不一致时停止提供相应选项。目录中的其他模板保留 Coder 创建入口。重启前核对已有的型号、数量和所选节点，失效时请使用 Coder 调整。新建工作区默认自动选机器。
4. 执行 `python3 -IBu scripts/review/check.py --only ops policy portal --race --browser`。虚构的八卡配置覆盖[门户](../web/lab-portal/src/tests/workspace-hardware.test.ts)和[发布检查](../scripts/review/r71/test_workspace_catalog.py)，正式扩容仍需在目标机器验证。
