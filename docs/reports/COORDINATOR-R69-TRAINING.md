# R69 从项目内直接读取训练数据

2026 年 12 月 24 日，新加坡时间。[新建 GPU 任务](https://coder.lab.apple1ab.site/lab/training/new)已上线。继续向 r22a、r22b 和 r44qaabf396 开放，账号额度、审批规则、个人盘和公共库权限保持原样。

## 学生使用

以 `~/projects/resnet/train.py` 和 `~/projects/resnet/data/train` 为例。项目目录填 `projects/resnet`，只读数据目录选“项目内”，填 `data/train`。下方预览最终路径。脚本照常读取 `data/train`，也可读取 `/input`。在项目外的数据选择“个人盘”，例如 `datasets/local-copy`。工作区终端生成的链接和历史任务也会回填原选择。审批流程见 [R68](COORDINATOR-R68-TRAINING.md)。

- 每个任务可以选一个目录。只读挂载指向本人原数据，准备代码时跳过该目录的内容。运行期间不要从别处改写输入。数据不会作为任务历史中的独立副本保存。
- 其他项目文件仍复制到 `~/LabRuns/<任务编号>/project`，受 512 MiB、5 万项限制。运行结束只留下数据挂载点的空目录。训练输出应写到项目副本中可写的位置。同级 `console.log` 和输出保留在个人盘，计入用量。
- 提交前会检查路径是否覆盖脚本。准备阶段先检查脚本、依赖清单、目录与代码大小，再复制并复核。未经选择的文件仍按普通项目文件处理。没有清除以往任务结果。

## 实现和证据

1. Runtime `f22fb889`，发布器 `ca9d0195`。同一 Home 卷在任务中使用不同的 [Kubernetes subPath](https://kubernetes.io/docs/concepts/storage/volumes/#using-subpath)。项目内输入的两个挂载均只读。运行时核对身份及只读标志。不把整个 Home 交给训练容器。11 项脚本测试、Go 静态检查和带竞态检查的 Runtime 测试通过。
2. 在两台计算节点上分别用临时内存卷、600 MiB 稀疏测试文件、中英文及带空格目录验证。两个入口读到相同数据，写入均被拒绝，结果目录可写，原始内容未变。该测试不占显卡。临时命名空间已删除。
3. 在正式集群，使用专门的验收账号、原个人盘和浏览器中的待发布版本。经真实申请批准一张标准卡一小时，基础额度保持 1 核、2 GiB、0 卡。审批不占卡，提交后只有一个单卡任务。CPU 工作区在提交前就已停止。核对实际挂载和训练日志，24 步 PyTorch T4 回归、损失验证、模型回读及退出码均通过。观察开始约 36.6 秒时任务已成功，含准备和调度。
4. 当时可用卡统计一度为 2，任务 Pod 只申请一张，结束后恢复为 4。相关调查见 [R70](COORDINATOR-R70-CAPACITY.md)。收回临时授权后在 CPU 工作区读取模型、结果、日志、源文件和输入，确认没有重复的数据副本。清除本轮合成项目、产物和临时实例，保留审批和任务记录。原工作区仍停机，测试占用和预留为零。两名学生的 13 个工作区状态、构建、运行中实例和额度与操作前一致。
5. 门户 `3ffa3098`，发布器 `c2bcde08`。类型检查、388 项常规测试通过。需要服务的 17 项另用三组联调检查，分别通过 9、8、8 项。生产构建无演示数据或工作树修改。单个脚本 515.57 kB，gzip 后 161.28 kB，仍触发 500 kB 建议值提示。
6. 发布 `portal-r69-993ac4d25888` 前验证旧 HTML 和新资源共存，切换后核实服务端 HTML 与静态文件摘要。真实账号浏览器覆盖 320、390、768、1360 像素，复查不同角色、登录、网盘、申请及回填。另用正式页面复核手机和桌面、浅色与深色。LAN 从 .205 访问 .206 的门户、任务、Coder、网盘与登录均通过 TLS 检查。

## 复核

使用 `scripts/operations/r69/inputs.py --verify` 和 `scripts/operations/r69/publish.py --verify`。R69 Runtime 摘要为 `5d2d186f0c9e45a750b3428d34fb8bd510fa23b97580f11e6c564db0ef94e684`。若需回退，先恢复 `portal-r68-0e112b4c139b` 入口，确认没有排队或在途训练，之后才可回退运行端。前版 Runtime 的服务端回退预检通过，未实际切回。验收脚本 `scripts/review/r68/accept.py --project-input` 会操作真实测试资源，不用于巡检。

本机证据在 `target/r69/{runner02,volume02,runtime-tests02,runtime-live01,runtime-back01,prepare01,accept01,all01,publish-live01,read-final-live,read-final-dark,entry-lan-final,fleetfinal}.log`、`target/r59/r69-cross1.log`、`target/r59/r69-final-live/` 与 `target/r59/r69-final-dark/`。
