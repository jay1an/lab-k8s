# 工程协作约定

## 当前入口

- 中央工作树 `/home/jay1an/coder/development`，分支 `integration/review-round6-closeout`。先读 git status、docs/STATUS.md、CONTRIBUTING.md 和本任务提示词；保留他人改动，不另建分支或工作树重做当前任务。
- 当前 R34：R34T Policy/Runtime 已发布。旧成员额度已释放，旧工作区、账号、NFS 挂载和兼容地址已退役。默认备份已迁到 NAS 并实测恢复，关闭旧入口后门户和管理员个人盘复测正常。见 STATUS。
- 统筹负责计划/审查/合流/QA/已授权现场集成，产品实现交原 worker。用户手动转发提示词，不自动联系其它会话，不自行新增 worker/子代理。派工写清并行部分及依赖。
- 每轮按需派工，在 docs/coordination/workers/<轮次>/ 下每位有任务的 Worker 单独一份 W编号.md。回复中分别给出文件链接和可单独复制的绝对路径读取指令。
- Worker 可能没有先前上下文。提示词写成独立、可直接转发的一段任务，注明工作树/起点、现象与证据路径、具体改动与保护范围、验收用例和命令、交付格式，以及等待哪个 worker 的哪个产物。收到确认后按实际提交和报告验收。
- 旧阶段记录原样归档于 docs/coordination/history/AGENTS-before-r34j.md，按具体问题查询，不作当前待办。

## 开发与验证

- 用户要求快速完成功能、做好目标测试；不例行重跑历史全矩阵、整包SHA、重复封装/下载。仅新改动、失败或实际疑点需要扩大检查。
- 区分源码、隔离协议、真实浏览器及现场证据；合成观察不能写成物理卷/GPU验收。缺QA先补QA，不未经复现直接派产品返工。
- 官方 Coder 成品+公开API+受控模板，Policy/Runtime/Resources/Portal独立开发。模板在 deploy/coder-pilot/，不重写上游Coder服务端；保留中文界面和官方连接功能。
- 源码是维护入口，现场修正回填源码。每轮本地提交；只有大进展验收后推当前工作分支，小轮不push，不自动合main。
- 结束简要更新docs/STATUS.md；报告放docs/reports/。入口只保留最新事实，历史用Git/归档，不继续堆长段落。

## 权限与数据

- Worker不sudo/su、不索取root凭据、不写真实集群/数据库/Secret/NAS/用户文件。允许自有临时目录/隔离数据库测试，清理自己创建的资源。
- 用户与统筹按已有授权联合执行现场，已有范围不重复确认。宿主机sudo由用户在终端输入密码，不在聊天接收、不改sudoers、不借privileged Pod绕过。
- 不重跑初始化/建号/恢复包，不擅自重启或删除工作区；发布前核实实际对象、范围，保留当前Home/PVC、数据库、凭据和用户数据。
- 已授权R34：保留r8-admin并迁100GiB盘到Longhorn；删除旧r8-member及明确无用试验；旧备份转真实NAS；解除依赖后最后停旧地址兼容。r22a/r22b不动。
- 本候选只迁空管理员源；门控窗口重新检查源为空，非空就停。不做通用非空复制，不建过渡PVC或临时200GiB额度。正常身份登记/init/READY，不SQL伪造成功。
- Git不接收私钥、密码、Token、kubeconfig、实际数据库备份、个人文件或镜像归档。日志脱敏；保留.kube/、.ssh/、真实Secret及共享缓存。

## 架构

- 身份/额度/个人盘/命名空间按不可变Coder UUID绑定。短用户名仅显示、URL和/home/<用户名>。Lab管理员以platform_admins为准，不从Coder owner或旧subjects.is_admin推断。
- CPU/RAM/GPU额度跨工作区累计，GPU按型号和整卡授权；利用率低不等于无占用，停止后由真实观测确认才释放预留。
- 个人盘为Longhorn单副本RWX，副本仅在两计算节点/data/longhorn，系统盘不纳入。本人多工作区共享，停止/删除保留文件；容量/文件系统用量/位置分别观测，暂不启用Scratch。
- NAS 192.168.1.201是外部设备，不加K8s；公共/datasets、/models只读挂载，不能挂整个NAS根。控制/data仅因遗留数据继续保留临时NAS逻辑。
- 当前 LAN 192.168.1.0/24：控制 .205、计算 .210/.211、NAS .201；控制 enp1s0 已实测 10Gbps，计算 25Gbps 来自用户先前观察。旧 10.0.0.179 存储兼容已退役；停用资源中的历史地址不得用于重部署。
- 普通工作区只调度计算节点，保持跨用户网络/存储隔离；禁止privileged、宿主Docker socket及任意hostPath。Coder P2P不等于任意网络可达。

## 构建下载

- 中央/集群Linux amd64，先核对工具架构；复用tools/、toolchain/、现有OCI/provider和节点缓存。
- 下载顺序：缓存→大陆可信镜像源→官方直连→必要时代理；总限速5MB/s、共享队列、指定唯一下载worker。历史10.0.0.180:7890不作为当前默认代理。
- 当前镜像离线导入节点containerd；后续可建NAS存储的私有OCI仓库，节点仍需本地缓存。不能用NFS tar路径代替镜像引用，不把共享NFS当containerd根目录。
