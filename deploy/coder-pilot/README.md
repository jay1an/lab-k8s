# Coder 隔离试点

在 `lab-coder-pilot` 和 `lab-coder-pilot-ws` 新建试点。Coder 固定到 v2.38.7 的 Linux amd64 manifest。复用已有 PostgreSQL 和 CPU 工作区镜像。两个 Namespace 执行 Restricted Pod Security，Coder 的 Kubernetes 权限限于试点工作区 Namespace 的 Deployment。数据库使用独立的临时卷和凭据；首次验收使用合成账号，依赖重建会清空试点数据。

`prepare.py` 将 Kubernetes API Service 和 Endpoint 的当前 IPv4 地址作为参数，生成两个 Namespace 和其他资源的 JSON。输出目录含 TLS 私钥和数据库密码，请保存在 Git 忽略且仅当前账号可读的目录。先对 Namespace 做 server dry-run，再创建 Namespace；对其余清单完成 server dry-run 后，用 `kubectl create` 部署。固定名称已经存在时，先检查归属及当前状态。

Coder 的 TLS 服务通过 `kubectl port-forward -n lab-coder-pilot svc/coder 18443:18443` 绑定回环地址，再用 SSH 本地转发访问。客户端将生成的 `ca.pem` 用于本次连接校验。工作区 agent 使用同一个 CA 访问集群内 Coder Service；工作区出站只允许 CoreDNS 和 Coder。Coder 控制面可访问集群 API、试点数据库及公共 HTTPS 以安装 Terraform provider。

当节点直接拉取 GHCR 速度不足时，可以用输出目录中的 `cached-base-patch.json` 切换到已缓存的 Debian 系基础镜像。用 `extract-binaries.py` 从官方 OCI layout 的固定 digest 中提取 Coder 和 Terraform。该脚本校验 Linux amd64 架构及所有 blob 的 SHA-256。在试点容器的 `/var/lib/coder/pilot-bin` 中写入两个可执行文件及 `SHA256SUMS`，复验后创建 `ready` 文件启动。工作目录是临时卷，Pod 重建后需要重新写入。

在允许联网的机器上可用 `terraform providers mirror -platform=linux_amd64 <目录>` 准备签名校验过的 provider，将目录复制进试点容器，再用容器用户的 `.terraformrc` 配置 `filesystem_mirror`。镜像下载和 provider 镜像目录不纳入 Git。客户端可通过 Coder 的 `/bin/coder-darwin-arm64` 取得与服务器版本一致的 Mac CLI，并用 `CODER_CLIENT_TLS_CA_FILE` 指向试点 CA。

`accept.py` 需要已绑定的合成 `home`、`datasets`、`models` 三个 PVC、计算节点上已有的固定镜像和可用 GPU。脚本在 TLS 隧道内创建合成账号，用 Coder 依次启动 CPU、GPU 工作区，并通过 Coder SSH 校验 cgroup、文件摘要和 GPU 型号。只有绑定了个人卷的账号才能启动工作区。模板导入预览只引用保留的占位卷名，集群准入拒绝该占位名。

## 推广前验收

从 Coder API 获取测试工作区的 ID，确认与 Deployment 和 Pod 的 `workspace` 标签一致。用 `prepare-rollout-egress.py --workspace-id "$WORKSPACE_ID" --exclude-cidr "$POD_CIDR" --exclude-cidr "$SERVICE_CIDR" --exclude-cidr "$LAB_CIDR"` 生成仅适用于该工作区的公网 IPv4 HTTPS 策略。确认实际集群和站点网段后进行 server dry-run，再创建策略。工作区模板把系统 CA 和试点 CA 合并到容器的临时目录，供公网 HTTPS 与 Coder 连接共同使用。验收用普通账号拉取 Git 仓库和安装固定版本 Python 包，并复测集群 API 和身份服务的端口仍不可达。删除本次清单创建的策略，再确认公网 HTTPS 恢复阻断。

用已有且独立的合成 NFS home 测试普通账号重开。模板发布时传入该账号的 Coder ID、已登记的 POSIX UID 和专属 claim 名称，启动后检查实际挂载。停止并确认 Pod 退出，重开后检查新 Pod UID 以及文件摘要。试点 NFS 卷采用 Retain，移除 PVC 前先确认工作区已停止。

在开给成员之前，控制面需要可重建的镜像和独立持久 PostgreSQL，成员需要固定的内网 HTTPS 入口和按用户绑定的个人卷。现有验收使用独立临时实例恢复 PostgreSQL，未切换运行中的试点数据库。固定入口需供浏览器及工作区访问，并支持 Coder 的 WebSocket 连接。VS Code 图形界面已用预先校验的服务端包通过编辑和保存实测，首次自动下载还需验收。

回滚前先停止合成工作区。核对两个 Namespace 的 `app.kubernetes.io/part-of=lab-coder-pilot` 标签和内容，再删除这两个 Namespace。试点数据库、TLS Secret 和测试资源随之清除；若另行接入静态 NFS PV，按对应 Retain 卷的交接记录清理。

## 内网浏览器入口

用 `gateway.py` 在现有 Caddy 的 `443` 监听器上添加 Coder 站点，沿用网关的内网来源白名单。浏览器可直接访问部署参数中的入口 IP。具备内网 DNS 后也可以使用证书上的 Coder 域名。客户端需信任实验室 CA，Caddy 到 Coder 则使用独立的试点 CA 和 Service 主机名做 TLS 校验。

部署包放在受保护的目录，包含 `gateway.py`、`plan.json`、`base.json`、`coder.crt`、`coder.key`、`coder-upstream-ca.crt` 和 `SHA256SUMS`。计划记录 `host`、`upstreamIP`、`baseRelease` 和 `baseConfigSha256`，分别来自批准的 DNS 名、当前 Coder Service IPv4、现有网关版本目录和已审阅的 Caddy JSON。用实验室 CA 签发包含 Coder DNS 名和入口 IPv4 的服务器证书。签发私钥不进入部署包。

用 `--trial-port` 渲染回环预演配置，验证 TLS、登录页和 WebSocket。核对现有入口路由及来源限制后，在控制节点校验 `SHA256SUMS` 并以管理员身份运行 `python3 -I gateway.py --bundle . --execute`。脚本创建独立的网关版本，重启服务，检查 Coder IP、域名和同一网关的既有路由。检查失败会恢复原链接并重启网关。手动恢复时在同一部署包执行 `python3 -I gateway.py --bundle . --rollback`，再从客户端复查网关各条路由。

该入口对合成账号开放试用。`Lab VS Code Web` 提供浏览器编辑器。工作区控制面继续使用试点 Service，控制面数据和正式用户接入仍按推广前验收要求处理。

## 自定义 CPU 和内存

在网页中从 Templates 选择试点模板，在 CPU (vCPU) 和 Memory (GiB) 中按需填写正数，最多三位小数。CLI 继续接受 `cpu=500m`、`memory=1Gi` 等旧值。每个 Pod 的 Kubernetes requests 和 limits 使用所填的 CPU、内存。创建时可在 Host 中选择 Automatic 或指定已加入模板的计算节点。所申请的资源需要同时在同一台节点有余量。已存在的工作区可用 Coder 的 Update 操作采用新模板版本；要重新选择 Host 或 GPU，需新建工作区。

Linux 的 `lscpu` 和 `free -h` 可能显示宿主机的 CPU 拓扑和内存总量。工作区的实际 CPU 和内存上限可以用 `cat /sys/fs/cgroup/cpu.max /sys/fs/cgroup/memory.max` 查看。第一行用配额除以周期得到 vCPU，第二行是字节数。CPU 达到上限会被节流，内存超限时进程可能被 OOM 终止。

### 个人目录和临时盘

登录目录和 `HOME` 使用 `/home/<Coder 用户名>`。`personal_homes` 按 Coder 不可变用户 ID 绑定独立预建 PVC 和 POSIX UID/GID，模板只读取当前工作区所有者的绑定。同一个人切换 CPU/GPU 模板时复用个人卷及 NFS 服务端硬配额。旧脚本的 `/home/dev` 仍指向同一卷。账号更名会更改登录路径，持久卷继续按 ID 绑定。使用绝对路径的 venv、脚本和应用配置在改名后可能需要更新。发放账号时先配置后端硬配额和独立 Retain PVC，再发布模板绑定。缺少绑定时构建会报错。

`persistent-home-policy.yaml` 仅约束工作区 Namespace 的 Deployment。它要求 `home` 使用真实 PVC 引用，阻止旧模板回退到临时目录。上线前确认运行中工作区均有个人卷并对清单做 server dry-run。回滚前先将模板指向已审阅的版本。保留该策略可继续阻止旧版本创建临时 home。工作区卷和文件无需迁移。

通过 Coder CLI 发布模板时，在各模板的 `--variables-file` 中提供一致的 `personal_homes`。下面是该字段的 YAML 示例，UUID、PVC 名称和 UID/GID 均需来自已核对的登记记录。

```yaml
personal_homes: '{"00000000-0000-0000-0000-000000000001":{"claim":"member-home-01","uid":20001}}'
```

个人卷适合代码、配置、用户级 CLI 和虚拟环境。容器以非 root 身份运行，系统根目录只读。系统依赖可放入按 digest 固定的镜像，数据和模型继续用共享只读卷。试点出站范围为 CoreDNS 和 Coder，下载和云端登录需要配置相应网络路径。

`Local scratch (GiB)` 可选，默认 0。填 0 时镜像内仍可见只读的 `/scratch` 占位目录。填正整数时，该路径挂载 Pod 独占的磁盘 `emptyDir`，在目前的两个计算节点上使用系统 SSD。Pod 删除或替换时清理，单独重启容器时保留。同一节点上的其他 Pod 不共享该卷。

例如填 100 时，卷的 `sizeLimit` 为 100 GiB，Pod 的临时存储请求为 100 GiB 加 128 MiB，总上限为 102 GiB，含日志和 `/tmp` 等本地开销。kubelet 发现磁盘卷超限时可驱逐整个 Pod，写入达到 100 GiB 时可能仍暂时成功。节点可用空间不足也可能提前触发驱逐。

Cluster 的 `Ephemeral storage` 显示 kubelet 上报的临时存储调度容量和 Pod requests。独立的 `Data · SSD` 显示节点 `/data` 的文件系统用量，当前未纳入工作区临时存储。若将大容量 scratch 放到数据 SSD，可在独立试点验证具备真实容量限制及自动回收的本地存储类，并用节点亲和性和延迟绑定将卷与工作区放在同一台计算节点。

### Coder 原生功能

试点模板的新工作区默认 8 小时后自动停止，用户可在工作区调度设置中修改，并可按需设置自动启动。先停止工作区再回滚模板版本，必要时恢复模板原有的默认 TTL。

管理员在 **Users → New user** 用用户名和密码创建本地账号。登录页填写 **Username** 和 **Password**。用户名全站唯一，大小写不同也算重名。登录后可在 **Account** 查看用户名。工作区以用户名生成 `/home/<username>`，个人卷按账号 ID 绑定。变更用户名会影响工作区 URL 和下次部署使用的 home 路径。

Coder 内部给省略邮箱的本地账号分配一个不可收信的占位地址。这类账号忘记密码时，由有权限的管理员在 **Users** 的账号菜单中重置。已有本地账号可用原密码和用户名登录，旧的邮箱登录请求仍兼容。账号创建后，需要按前述流程绑定持久个人卷，才能启动工作区。

本地账号创建、改密和重置接受 5 到 64 个字符。纯数字或纯小写字母也可以。

Stop 删除计算 Pod，Coder 在 PostgreSQL 保存工作区、参数及构建记录，Start 创建新 Pod。Delete 移除 Coder 工作区，个人卷按账号 ID 继续保留。当前 Coder PostgreSQL 使用临时卷，替换数据库 Pod 会丢失工作区记录。

工作区的 Update 会应用模板的活动版本，运行中的工作区会重启并断开连接。持久个人卷继续挂载，`/scratch` 会随旧 Pod 清除。Logs 展示 Coder 启动脚本的日志，新模板通过原生 `coder_script` 记录启动和 home 路径。Kubernetes 调度事件与容器 stdout/stderr 由集群侧查看。顶栏 Default 的延迟是浏览器到 Coder HTTPS 入口的探测值，工作区连接延迟在工作区卡片中显示。

Account 下的 SSH Keys 是 Coder 创建账号时生成的 Git 密钥。把公钥加入 Git 服务后，工作区内使用 SSH 地址的 Git 命令可以通过 `GIT_SSH_COMMAND` 调用它。浏览器 Terminal、`coder ssh` 和 VS Code Desktop 使用 Coder 会话和工作区访问权限。Git 服务仍需从工作区网络可达。[Coder Git 认证](https://coder.com/docs/admin/external-auth/#ssh-authentication)

内网 IP 入口可用 Web Terminal、Coder SSH、桌面 VS Code 和 `coder port-forward`。工作区可设置启停计划、收藏及下载构建日志。Account 设置提供 SSH Keys、Tokens 和 Secrets。Secrets 注入在下一次启动生效。当前使用本地账号，Coder 的默认 GitHub 登录及默认 GitHub 仓库授权已关闭。

### JupyterLab 和浏览器端口预览

从 **Templates → Lab JupyterLab** 创建工作区，启动后打开 **JupyterLab**。Notebook 保存到个人 home。JupyterLab 4.6.6 和 Python 内核包含在固定 Linux amd64 镜像中。构建时用 `requirements-jupyterlab.lock` 校验 Python 3.13 的 Linux amd64 wheels，将它们安装到临时目录后传给 `workspace/assemble-jupyterlab.py`。在完成镜像导入和运行验收的计算节点发布模板。

登录 Coder 的内网域名后，可从工作区 **Open ports** 打开运行中的 HTTP 或 HTTPS 服务。浏览器使用独立的通配 HTTPS 子域名，Coder 按工作区所有者校验访问。试点 DNS 只为 Coder 内网域名及应用子域名应答。使用单独的内网 DNS 转发，或在 Mac 将该域名配置为专用 resolver。浏览器仍使用实验室 CA。部署时先验证通配证书、网关与 DNS，再以 `prepare-rollout.py --browser-host` 启用预览。已有工作区可以直接使用 Open ports。

### 工作区之间的连接

新版模板的工作区卡片显示 **Workspace Network Address**，终端可用 `printenv WORKSPACE_DNS_NAME` 查看同一地址。该 DNS 名通过 Kubernetes headless Service 解析到当前 Pod，Stop 会删除服务，Start 后同一工作区恢复原 DNS 名。更新旧工作区时先保存临时文件。单纯传递文件可以使用同账号共用的个人 home。

同账号的工作区可在同节点或跨节点使用 TCP 直连。训练协调端使用主工作区的网络地址，监听 Pod 网卡上的 TCP 29500。规则允许同账号的其他 TCP 端口，以供 NCCL 等框架建立数据连接。Kubernetes 根据来源和目的 Pod 的 Coder 所有者 UUID 匹配策略。其他账号即使知道 DNS 名也无法建立连接。Pod 内未挂载 Kubernetes API 凭据。

例如用 PyTorch DDP 在两台节点各创建一个双卡工作区，把主工作区的 DNS 地址替换进下面命令。在两个工作区使用同一个任务 ID 和兼容的 CUDA、PyTorch、NCCL 环境，各执行一次。训练脚本需要初始化分布式进程组。

```sh
torchrun --nnodes=2 --nproc-per-node=2 \
  --rdzv-backend=c10d --rdzv-id=run-01 \
  --rdzv-endpoint=PRIMARY_WORKSPACE_DNS:29500 train.py
```

发布时在试点 Namespace 为 Coder 的 ServiceAccount 添加 Service 的生命周期权限。用 `workspace-peers.py` 从与模板一致的 `personal_homes` JSON 生成每账号策略，先做 server dry-run，再应用。发放新账号时同步新增对应策略。回滚网络放行可删除该批次创建的策略。若需要撤销 Service 权限，先切回旧模板，并让新版工作区完成停止及 Service 清理。

### 工作区资源与 GPU

活动模板在创建时显示 GPU 选项。发布时用 `available_gpu_model` 与 `available_gpu_count` 提供经过验证的节点型号标签与整卡数。`gpu_model` 只决定旧 GPU 模板默认选择一张卡，CPU 模板默认不选 GPU。GPU、CPU、RAM 和卷访问都须在同一节点满足。Kubernetes 的 `nvidia.com/gpu` 负责分配具体物理卡。按设备 ID 申请需要支持此能力的设备驱动和调度接口。

工作区卡片通过原生 `coder_agent` metadata 展示本容器 CPU 和内存用量、实际节点，以及已分配 GPU 的型号、利用率和显存。GPU 数量与容器可见卡数不一致时，卡片显示指标不可用。集群总览与工作区指标采用各自的来源。NVIDIA 驱动和容器运行时由节点维护，用户可在 home 安装兼容的 CUDA 用户态库、Toolkit 和框架。

创建前可在 [Cluster](cluster-dashboard/README.md) 查看每台节点按 requests 计算的剩余 CPU/RAM，以及每张卡的分配状态、利用率和显存。节点文件系统用量与 Kubernetes 临时存储预留分别显示。节点资源变化较快时可使用 Automatic，让调度器在已验收节点中选择。

新增节点前，确认节点的计算标签、GPU、固定工作区镜像和个人卷挂载可用。若 NFS CSI DaemonSet 固定在原节点，使用 `extend-nfs-csi.py <源 DaemonSet JSON> <新节点名> --name <新 DaemonSet 名>` 生成额外节点清单。server dry-run 后应用，确认新节点的 CSINode 注册 `nfs.csi.k8s.io`，实测挂载后再将该节点写入模板变量 `alternate_compute_nodes`。

### 浏览器版 VS Code

`workspace/vscode-web.Dockerfile` 固定已有 Linux amd64 工作区镜像与 code-server 发布归档。构建时提供已校验的归档，并在目标节点缓存镜像后，为专用模板设置其 digest 和 `enable_vscode_web=true`。code-server 在工作区回环监听，Coder 的 `coder_app` 仅允许所有者访问。试点使用内网 IP 的路径路由，保持 Coder 默认的跨账号访问限制。编辑和项目文件保存到个人 home。试点的编辑器运行目录与扩展目录位于 `/tmp`，以适配当前 32 MiB 个人卷。正式部署可在个人卷容量扩大后持久化这些目录。JupyterLab 可按相同的镜像和应用方式另行接入。[Coder Web IDE](https://coder.com/docs/user-guides/workspace-access/web-ides/)

先在内网入口登录，再从 Templates 用 `Lab VS Code Web` 创建工作区。工作区就绪后点击 `VS Code Web`。未登录时直接访问应用链接，当前入口会把登录重定向指向集群内部地址。
