# 给原W1：首批环境镜像、Agent布局与Registry准备

继续你原工作树/分支，不新建worker。先读中央 `/home/jay1an/coder/development/AGENTS.md`、`docs/coordination/IMAGE-ENVIRONMENTS-R15.md`、本文件。合入本轮统筹起点时保留你已有改动，不reset/rebase丢文件。Home R14L已真实完成，停止旧轮任务，不重做存储。

你只负责新增 `deploy/workspace-images/`（配方/锁/metadata/工具入口/检查）、`deploy/image-registry/`（待联合部署方案/清单），及 `docs/reports/W1-R15.md`。不改主模板、Runtime、Policy、Portal或共享OpenAPI。

用户在转发前新增具体GPU型号需求，同读中央 `docs/coordination/GPU-TYPES-R15.md`。在上述metadata中提供精确GPU类型/显存及镜像兼容样例给W2/W3；不把standard/premium标签当硬件类型，不将混卡节点总卡数重复计为每型号空闲。当前只有4张T4，其他SKU只能作为明确合成样例，不真实改节点或驱动、不改冻结Resources API。

1. 先盘点可复用CPU VS Code/JupyterLab/CUDA 12.8.1 base、旧构建归档和节点缓存记录；不要重新拉已有大镜像。给出cpu-dev、cuda-dev、pytorch-gpu三系列的共享配方、实际版本表、预估大小和依赖。优先交轻量cpu-dev，GPU系列需验证T4/驱动/PyTorch架构后再定，不能把base当devel。
2. 工具安装系统只读目录，支持任意已分配UID/GID（当前10000、10001），Home被挂载后仍可找到python、code-server、jupyter、codex、claude、dsh；具备当前模板所需tini/bash/nss_wrapper/证书等。用户venv保存在Home，系统apt走新镜像，不提供sudo/容器socket。
3. 按官方Linux发行固定Codex、Claude Code、`@deepseek-ai/dsh`具体版本。不是第三方DHS桌面程序，也不在每次启动运行npx latest。无凭据构建/打包，工具只预装，用户各自登录；无模型调用费用或真实账号测试。关闭平台所管理工具的自更新，尤其Claude共享NFS原地覆盖风险；浏览器dsh若未验证子路径/WebSocket/owner-only代理则只做CLI入口，别直暴露端口。
4. 处理多工作区/NFS：Codex新版本官方DELETE journal/跨节点POSIX锁、daemon socket限制必须有针对性方案和测试。不要用同一个WAL DB让两个节点同时打开；本机fixture不等于真实NAS通过。若SQLite临时放本地，要明确停止丢索引的限制，不能声称会话完整恢复；凭据/配置/代码仍属个人Home。不要修改服务器自己的HOME/CODEX_HOME。
5. 轻量Registry选型采用OCI Distribution单实例优先，后端独立于Home，先control独立/data目录，未来NAS可迁。给出具体对象/持久卷保留、读写身份、TLS/节点CA信任、已有版本引用下GC/回滚步骤；不实际部署、不改NFS/containerd，不要求NAS加入集群。
6. 下载严格合计≤5,000,000 B/s，用用户Mac代理10.0.0.180:7890。本轮你是唯一worker下载者，先持有中央 `target/image-download.lock` 的独占锁；优先只交清单/复用归档。逐个工件下载可curl限速，不许并发各5MB/s，也不能让npm/apt/安装脚本/OCI pull绕过总限速。若构建需要内部下载，先实现并用本机模拟流量验证统一限速出口，或把依赖逐个限速下载后离线构建。代理不可用就报告待输入，不回退直连。
7. 允许普通用户隔离构建/本机smoke，无root、无宿主高权限socket、无镜像导入/集群写。测试检查挂空Home、任意非root UID、只读根、tool --version、Python import、Jupyter/编辑器启动、无启动时下载；有CUDA条件才实测GPU，未条件标待联合。不要增加只检查自身字符串的测试或整包SHA流程。

交付可执行配方和清楚的已构建/待下载/待GPU实测状态，发给统筹metadata样例供W2/W4（通过报告文件，不直接跨任务发消息）。报告记录下载来源/具体版本/真实命令结果，不含账号/密钥；不要用占位digest声称已发布。
