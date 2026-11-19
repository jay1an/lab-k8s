# R15：环境镜像、申请、版本和工作区生命周期

2026-11-18。用户要求继续真实CPU试点，并增加CUDA、Python、浏览器VS Code/JupyterLab、Codex/Claude Code/DeepSeek Harness Linux环境，普通用户可申请管理员添加或更新环境。本文是统筹设计和派工依据，不代表功能已经上线。

转发worker前用户补充按3090/4090/A100指定GPU分配，见 [GPU-TYPES-R15.md](GPU-TYPES-R15.md)，作为同一轮附加要求。环境镜像与具体GPU授权分开，型号/显存/整卡选择贯穿申请审批和调度；等级仅标签。当前现场仅T4，不能宣称异构型号已可分配。

## 当前真实基线

- 中央起点 `a4c550c`，Home验收见 `docs/reports/COORDINATOR-R14L.md`。两名测试用户各100GiB、独立UID/project、Home READY，预算和历史数据保留。
- 两计算节点Node image inventory均有已接受的CPU+code-server、JupyterLab和CUDA 12.8.1 base；旧模板来源及版本见 `deploy/coder-pilot/workspace/profiles/README.md`。CUDA base并不包含完整Python/PyTorch/编译器/IDE。
- R15统筹已经使用阶段A实际TLS渲染7对象，真实server dry-run通过；短暂接入两owner作用域的5个准入对象和2个公开CA ConfigMap后，普通Pod真实dry-run复现静态CEL `no such key: hostNetwork`。已仅撤回这5个新准入对象，旧策略/Home/Runtime保持，两CA ConfigMap保留。当前两个Namespace无Pod，没有发布模板或打开CPU池。私有证据 `target/prepare-cpu-r15/evidence/`。
- 这个失败交原W3先做R15A小修；不能因manifest dry-run通过而宣布工作区通过。统筹继续实际部署，worker不操作集群或root。

## 环境种类与工具布局

首批是三个可复用的环境系列，不按每个工具组合复制无限多份镜像：

| 系列 | 内含 | 定位 |
| --- | --- | --- |
| cpu-dev | Python/venv、git、常用构建工具、code-server、JupyterLab、Node LTS、三个编程Agent | 日常开发及CPU验证 |
| cuda-dev | cpu-dev能力 + 已验证兼容现场T4/驱动的CUDA开发工具链 | 需要nvcc/自定义CUDA扩展 |
| pytorch-gpu | 已验证的Python/PyTorch/CUDA组合 + 同样IDE/Agent | 常见训练与Notebook |

实际构建可选择合适官方基础镜像和共享配方，不要求三个系列物理FROM依赖相同。CUDA/PyTorch版本由现场驱动及T4(sm_75)兼容性决定，不直接追最新；所有版本先标待选/待测，禁止把缓存CUDA base写成已完成GPU开发环境。

code-server是当前已复用的浏览器编辑器；本机VS Code远程连接继续由官方Coder Agent提供，不把两种server混称。可在同一环境开放多个owner-only入口，无须为CLI单独构建一份大CUDA镜像。工具有无与GPU访问授权无关。

工具安装在镜像 `/opt/lab-tools/<tool>/<version>` 或同等只读系统目录，提供稳定命令；不要安装到将被Home卷遮住的 `/home/dev`。用户代码、venv/conda环境、配置在个人Home。Python环境须记录解释器/lockfile，换基础Python大版本时可以重建，不承诺旧venv跨ABI可用。系统apt库/编译器变动进入镜像新版本；普通用户无sudo、不能写只读系统根。

三个Agent按官方Linux入口安装并固定具体版本：

- Codex：官方Linux CLI；用户自己的登录/API凭据，不包含管理员凭据。官方支持NFS方案仍需实际跨节点POSIX锁、DELETE journal模式和兼容版本验证；不能在共享NFS上沿用默认WAL或共享跨节点daemon socket。按工作区划分会话目录，明确哪些状态可持久化。没有测过锁则把SQLite放工作区本地、明确重建不保留该索引，不宣称无损会话恢复。
- Claude Code：固定系统级只读版本，平台管理升级，禁止自动在共享Home原地升级/删旧二进制；验证官方 `DISABLE_UPDATES` 控制及 doctor。用户配置/凭据仍归本人。
- DeepSeek Harness：用户确认Linux版，采用官方 `deepseek-ai/deepseek-harness`，命令为 `dsh`，npm包 `@deepseek-ai/dsh`；不是第三方桌面壳。当前官方README标开发者预览。构建时安装固定版本，运行不使用会临时下载latest的npx。若开放Web UI，仅绑定容器回环并经owner-only Coder app代理，不直接暴露NodePort/宿主端口；确认子路径/WebSocket是否受支持，未测则先CLI/SSH端口转发。

预装仅保证程序可启动，不代表已有付费服务权限或模型额度。凭据不进镜像/配方/日志/公开API；项目代付需另设受控密钥/用量方案。现有NetworkPolicy不能为工具随意放开全网；把实际认证/API必需域名、代理及DNS列成待统筹验证的输入。

## 仓库、NAS与缓存

采用轻量私有OCI Registry作为发布入口。NAS可以承担仓库后端及归档存储；NAS不是Kubernetes节点，Pod也不从NAS的tar文件直接启动。当前先规划control的独立 `/data/lab-image-registry`，不混入Home、配额注册表或用户目录；部署/root/DNS/节点CA等由统筹单独准备联合步骤。

数据流：管理员构建 → 私有Registry → 计算节点本地镜像缓存 → Pod；NAS保存Registry后端/备份。节点运行时仍需要本地镜像空间，不直接把containerd整个根放NFS；缓存清理和Registry版本清理独立。先单实例Registry和独立存储，验证所选NAS协议的写入/rename/一致性；不为小试点先引入重型Harbor。写权限只给构建/管理员，节点按需要读取。

## 版本和更新

镜像环境有稳定environment ID，版本有独立不可变ID及人类可读版本号，例如 `cpu-dev/2026.11-r1`；后台记录具体镜像digest、工具版本、Python/CUDA/PyTorch组合、来源配方和测试结果。这些用于确定运行内容，不恢复整包SHA对账流程，也不把长摘要作为主界面。

修改apt包或Agent版本 → 新配方/lock → 构建新镜像 → 测试 → 新模板版本/可信登记 → 发布。原版本保留，已有运行中Pod及训练不被自动替换。升级必须由用户主动确认停止/保存进程状态并切换到新模板版本后重建，挂同一Home。单纯向Registry推送镜像不会改变运行中容器；普通stop/start也不保证换到新模板版本。禁止覆盖同一tag假装升级、禁止对运行Pod做apt升级后docker commit作为正式发布。

版本状态：draft/testing/published/deprecated/revoked。published可用于新建；deprecated不再推荐/默认新建，已有工作区可按原版本重启；revoked阻止新建和重启，既有运行进程由管理员协调处置，不能自动清Home或强杀训练。删除仓库版本前核查所有工作区/模板引用及回滚保留；不是只保留“最近两版”。镜像回滚也不会自动回滚Home中的用户数据或venv格式。

## 申请与最小接口

用户提交用途、所需软件/版本、基础环境、是否GPU/是否需要nvcc、参考来源、关联已有环境。用户不能让后端直接执行上传的Dockerfile/任意RUN命令。管理员审核后人工构建/测试/登记；approve不等于built/published，失败原因和交付版本可查。先不做门户内自动CI构建、定时自动更新或任意第三方镜像启动。

新增契约为 `contracts/R15-ENVIRONMENTS.openapi.yaml`，作为既有v1.1接口的增量。统一前缀 `/api/v2/lab/platform`，沿用Cookie身份、CSRF、Idempotency-Key与现有错误结构：

- `GET /environments`，`GET /environments/{environment_id}`：用户可见目录和已发布/适用版本。
- `GET/POST /image-requests`：仅自己的需求；`POST /image-requests/{request_id}/cancel`只取消本人待审核需求。
- `GET /admin/image-requests`，`POST /admin/image-requests/{request_id}/review`：Lab管理员审核。
- `POST /admin/image-requests/{request_id}/progress`：人工登记building/testing/available/failed；available必须关联一个已发布版本，不伪造自动构建进度。
- `GET/POST /admin/environments`，`POST /admin/environments/{environment_id}/versions`：登记环境/不可变候选版本。
- `POST /admin/environments/{environment_id}/versions/{version_id}/publish`：发布已经过实际构建与启动验证、绑定具体官方Coder模板/版本的候选；不接收普通用户传来的image/tag作为授权。
- `POST /admin/environments/{environment_id}/versions/{version_id}/status`：弃用/撤销与理由；不提供默认删除真实仓库内容的接口。

W2先交上述增量OpenAPI和代表性JSON，W4据此接线；W1提供镜像metadata样例；W3把目录版本与可信模板发布对应起来。第一个小批次可以先完成人工登记、需求申请/审核/状态闭环，再对接构建产物，不能以fixture宣称真实镜像已发布。状态枚举请求：pending/reviewing/approved/rejected/building/testing/available/failed/cancelled；详情含创建人、用途、软件清单、审核理由、交付environment_version_id和时间。普通成员不可读他人需求、管理员内部记录或写任何目录/状态。

## 生命周期对用户的含义

| 操作 | CPU/RAM/GPU | 内存/进程 | NAS Home | 临时目录 | 环境版本 |
| --- | --- | --- | --- | --- | --- |
| 运行 | 实际占用 | 运行 | 挂载 | 可写 | 当前固定版本 |
| 停止 | 工作负载消失并经观察确认后释放 | 不保存 | 保留原文件/身份/配额 | `/tmp`消失；Scratch当前关闭 | 默认保留原模板版本 |
| 删除工作区 | 同样等真实释放 | 不保存 | 继续保留，不删个人数据 | 同上 | 工作区定义/运行环境删除，镜像共享缓存不由此删除 |
| 更新环境并重建 | 先停止/确认释放，再按新规格申请 | 从程序入口重新启动 | 挂同一Home | 新建 | 显式选择的新版本 |

首版UI使用“停止”，不称“休眠/内存挂起”。训练要由程序将checkpoint写Home，启动后自行恢复；不承诺容器/显存快照。停止保留的是工作区配置和NAS文件，不是整台虚拟机状态。Scratch若以后启用，生命周期另按数据SSD受控卷回收，不能把emptyDir说成NAS持久盘。

## 下载与交付约束

2026-11-19用户更新：代理流量有限，后续新下载优先中国大陆可访问的可信镜像源，迫不得已才用代理；当前已在下载的任务不切源、不重启或重下。顺序为：现有本地/节点缓存→有对应目标的大陆可访问可信镜像源→官方源直连→最后使用Mac `10.0.0.180:7890` 代理。后续尚未开始的wheel/apt/npm等依赖同样遵守；不因某类镜像源可用就假定它同步了CUDA专用wheel、厂商二进制或所有OCI仓库。

使用前只做小范围可达性/目标版本与架构检查，选择官方公布或可信机构维护的源；没有原目标就降级，不替换成相似tag或未经核实的二进制。不通过代理下载本已可从大陆镜像源获取的大文件。记录实际来源和选用理由即可，不增加整包重复SHA流程。配置只对本次下载/构建生效，不改全局代理、HOME或宿主系统软件源。

原有总速率不超过5,000,000 B/s和单一下载队列约束继续保留，除非用户另行改变限速。W1/统筹持中央绝对共享锁；其他worker只交清单。逐文件curl可用 `--limit-rate 5000000`，不能并行开多个各5MB/s或让apt/npm/OCI层子进程绕过总限速；可先受控下载再离线构建。Mac代理仅在降级需要时显式配置，不能把它误写成服务器127.0.0.1:7890。此次统筹未修改正在下载的进程或流量路线。

四worker沿用原分支/工作树；根、NFS、镜像导入、registry落地、集群/真实库/网关与账号写均由统筹联合验收。禁止为这一轮重做整包SHA、旧身份矩阵、Home安装或重seed预算。报告必须分开已实现/本机测试/真实上线/待输入。

## 官方资料（2026-11-18核对）

- Kubernetes镜像版本与拉取：https://kubernetes.io/docs/concepts/containers/images/
- CNCF Distribution仓库存储：https://distribution.github.io/distribution/about/configuration/
- Codex Linux CLI：https://learn.chatgpt.com/docs/codex/cli
- Codex NFS要求：https://learn.chatgpt.com/docs/environments/network-file-systems
- Claude Code安装/受控更新/网络盘：https://code.claude.com/docs/en/setup
- DeepSeek官方Linux工具：https://github.com/deepseek-ai/deepseek-harness/blob/master/README.zh.md
