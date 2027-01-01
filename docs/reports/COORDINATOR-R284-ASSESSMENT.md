# R284 上线后工程复查

2027 年 1 月 1 日晚至 2 日凌晨（UTC+8）复查了集成分支 `integration/review-round6-closeout` 的 `2fe30d59`、后端 `r284b` 和门户 `portal-r284-91106ec6bd30`。线上只读巡检。本轮复现使用临时个人目录、隔离 PostgreSQL 和浏览器测试数据，未启动真实训练、改动师生文件或扣减实际授权。真实双机训练数据见[上线验收](COORDINATOR-R284-REVIEW.md)。

**建议继续试用，先修正可能选错断点和浪费单次授权的两条路径。** 保留 Coder 交互工作区、独立训练和网盘分工。权限、额度与机器预留由 Policy 在同一事务处理，Runtime 独立检查执行条件并确认回收。这套划分适合当前两台计算节点。最值得简化的是跨组件重复判断和发布流程。

## 一、修正续训选择

| 检查 | 在当前版本复现的结果 | 修复验收标准 |
| --- | --- | --- |
| 项目自带旧断点 | 提交前已有 `outputs/step-100.pt`，准备完再创建 `step-48.pt`。自动选择了原有的 100，摘要与提交前相同。手选 48 能选对。换成旧 20、新 48 后自动选对 | 自动选择先按初始项目清单排除输入，再比较新增候选。只有原始输入、来源无法判定或多个实验混合时，提示明确选择。允许手选可信旧文件 |
| 手填单个分片 | `checkpoint-19` 含训练状态、优化器、调度器、权重索引和两片中的第一片。选目录返回 `checkpoint_invalid`。填 `outputs/checkpoint-19/model-00001-of-00002.safetensors` 和 `--resume_from_checkpoint` 可进入派发 | 对明确属于分片组的文件提示选择上一级目录。CPU 校验完整组后再派发。补测少一片、完整两片和独立单文件，保留自定义脚本的单文件用法 |

[准备程序](../../services/lab-runtime/internal/training/runner.py)先在 `auto_checkpoint` 中按名称选断点，随后 `prepare` 才读取 `.lab-project`。单文件分支只核对字节和摘要。[门户](../../web/lab-portal/src/lib/trainingResume.ts)和[请求检查](../../services/training-hardware/resume/checkpoint.go)都接受上述分片路径。将 CPU 实际生成的两份准备回执分别送入[派发逻辑](../../services/lab-policy/internal/store/training_dispatch.go)，两个独立测试用例均进入 `starting`，各自新授权的 `uses_consumed` 变为 1。对照组的新建单文件也能正常派发。

此前“缺片会在用卡前拦截”的结论仅适用于选择整个分片目录。复现文件使用占位字节，未加载模型，不能据此推断已有学生损失进度。原项目带 `last.ckpt`、本次没有写出新断点时，自动查找也会选中原文件。若脚本改写了原文件，项目摘要校验会按设计拒绝续训。修复时保持内容校验与训练脚本分工，平台无需解包或反序列化模型。当前有新旧文件混放时，手选本次生成的文件或完整目录，并核对日志中的恢复步数。

## 二、减少学生需要猜测的地方

1. **看不到已占用的空间。** [准备阶段](../../services/lab-runtime/internal/training/runner.py)复制项目后才安装依赖。4 MiB 测试项目准备成功后占 4,194,359 字节，模拟安装失败后仍有 4,194,349 字节。另测已排队后取消，策略记录没有 `started_at`。[门户](../../web/lab-portal/src/api/training.ts)依据启动状态决定是否显示文件，两种详情在 390 和 1360 像素宽度下都没有“整理文件”入口。学生仍可在工作区检查 `~/LabRuns`。建议把“生成过文件”和“启动过训练”分开记录，确认无写入后再给出目录入口。[续训资格](../../services/lab-policy/internal/store/training_resume.go)仍单独校验，能整理文件不代表能继续训练。清理前核对是否有续训依赖原目录，保留用户输出。
2. **启动器和训练方式混淆。** 以 `torchrun` 运行的[门户分片示例](../../web/lab-portal/src/examples/train_fsdp.py)在[历史列表](../../web/lab-portal/src/hooks/useTaskSearch.ts)和[详情](../../web/lab-portal/src/pages/TrainingDetail.tsx)都标作 DDP。建议显示“torchrun · 双机四卡”，仅在有明确信息时显示 DDP 或 FSDP。另测续训详情的“复制命令”只复制了 `python train.py`，不含单独配置的恢复参数。改名“复制基础命令”，复用断点继续走专用入口。
3. **四卡任务可能等不到同时空闲。** [调度器](../../services/lab-policy/internal/store/training_dispatch.go)允许后到的小任务利用空闲卡。模拟两台各两卡，始终有一张被占，先来的四卡任务等待 23 小时后，单卡任务仍可启动。自提交起 24 小时四卡任务超时。详情的“已排队”从准备完成起算，两者的起点不同。此例只能证明等待和超时行为，无法归因给后来的单卡任务。先保留空闲卡利用方式，在已排队时间旁显示等待截止时间和还缺的资源。实际频繁超时再考虑预约时段，避免长时间空留三张卡。

## 三、代码和交接

**常规业务代码工整，跨服务改动更难接手。** 在上述提交中，`services` 下 691 个 Go 文件有 690 个符合 `gofmt` 格式，唯一差异在[测试文件](../../services/lab-policy/internal/httpapi/exchange_state_test.go)。排除测试、夹具和声明文件后，335 个服务端 Go 文件的行数中位数为 120，6 个超过 500 行。门户 `src` 的 211 个 TS/TSX 文件中位数为 98 行，已开[严格类型检查](../../web/lab-portal/tsconfig.json)。这些指标反映排版和阅读范围，业务边界仍需看具体修改要动几处。

建议按以下顺序处理。

1. **先固定行为再拆执行器。** `runner.py` 的 886 行同时处理项目清单、依赖、断点和进程生命周期。先给门户、Go 请求校验和 Python 准备阶段共用一组输入与预期结果，覆盖上面的失败路径、旧任务缺清单和正常完整目录。再按职责拆模块，发布时仍能从对应提交生成可独立运行且可校验的执行包。保留各层必要的独立检查。
2. **降低版本管理耦合。** [版本清单](../../scripts/operations/r71/versions.py)包含 126 个状态和 127 对相邻切换，最近 100 次提交中有 18 次改动。[发布入口](../../scripts/operations/r71/backend.py)直接引用 R74、R75、R77、R79 的实现。建议将通用发布逻辑、不可变版本记录、历史迁移分开。以当前及紧邻回退版本离线重建一致、合法切换集合不变、跨版本跳转仍被拒绝为验收条件。不可按目录序号删除旧程序。
3. **收敛协作分支。** 复查时 GitHub 的 `main` 在 R79，集成提交 `2fe30d59` 领先 379 次提交，差异达 1,491 个文件。新同学默认克隆取不到现网实现。先按[接手指南](../operations/HANDOVER.md)核对分支、提交和组件清单。建议把下一次稳定合并独立于上线安排，之后缩短合并间隔。仓库有本地检查入口和 PR 模板，未见 GitHub Actions 工作流。可将不依赖集群的契约和文档检查放在 PR 上，现场验收仍在受控环境执行。

## 四、现场与验证范围

- 访问检查 12 项通过，巡检 74 项通过。4 台机器就绪，2 台计算节点各有 2 张 T4。10 块卷有近期备份，6 块个人盘回执正常。此次只查状态，未执行灾难恢复。
- 控制面 20 项通过，1 项历史延迟提醒。近 24 小时有 17 条 etcd 应用请求延迟记录，其中一次跨命名空间列举 ConfigMap 的返回量为 113.3 MiB。最近一小时没有新增记录。约 45 秒的现场采样内有 1,105 次 API 请求，未见 5xx 或限流。不能从单次大响应推断所有慢请求的原因。
- [中心发布缓存](../../scripts/operations/release_inventory.py)上界 123.25 MiB，计入[个人网盘程序副本](../../scripts/operations/lab_health/dav_cache.py)合计上界 135.25 MiB。中心本身的提醒值为 160 MiB，上限为 192 MiB。该估计与 etcd 实占、个人文件容量分开计算。扩员前优先避免全量读取配置，再评估把共用程序放入固定摘要的镜像。每个人的授权和卷继续分开。
- [六项程序重建](../../scripts/review/service_builds.py)与清单摘要相符。训练执行器、策略存储和门户受查源码与各自发布提交一致。
- 从同一 Git 提交分两次跑完[本地检查](../../scripts/review/README.md)的 13 个分组，全部通过。包括门户 754 项、运维主套件 540 项、训练执行器 29 项与续训 16 项，以及登录、个人盘、网盘和论文师生流程。以上新增问题由额外构造的用例复现，未计入既有套件。浏览器、CPU 准备、策略数据库分层核对，未把模拟派发当作实体卡运行。

在指定提交上复查的命令如下。请按本地检查指南准备工具链和离线依赖。

```bash
python3 -IBu scripts/review/check.py --committed --only docs ops portal http policy runtime --browser --race
python3 -IBu scripts/review/check.py --committed --only student resources storage exchange cloud accounts paper-roles --nextcloud --browser --race
python3 -IBu scripts/review/service_builds.py
```
