# 原 W1 R26：复用缓存、补齐工作区工具

继续 `/home/jay1an/coder/worktrees/w1-platform-storage` 原分支，先安全同步中央最新已接收源码。
你只做镜像、工具清单和交付包；不root/SSH/节点导入/集群/账号/Secret/用户文件/工作区启停。

2026-11-27实测：当前活动模板68050cc3只批准一个环境cpu-vscode-web-v4-145-2，实际工作区
镜像为 `lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab`。
普通UID31011/31012、Debian13、Python3/Git/curl/apt、code-server4.145.2；PATH无ip/ping/
sudo/Node/npm/Jupyter/Codex/Claude/dsh，根只读。不能把已有cpu-dev候选内容说成线上已有。
本机Buildah默认缓存已有cpu-dev:r15k、cuda-dev:r15s、VSCode及Jupyter镜像；历史README
“not built”已过时，先核实并复用，不重拉大镜像。

交付：
1. 记录真实缓存镜像库存与软件版本/路径，区分“缓存候选”“可启动”“正式批准”。补一份
   CPU开发诊断环境，优先以已验cpu-dev为基础，包含Python虚拟环境、Git/curl/CA、VSCode、
   Jupyter，以及已有已接受的Codex/Claude/dsh闭包；本轮重点新增iproute2、iputils-ping、
   基本DNS诊断。CUDA只盘点兼容候选，不因GPU大构建阻塞CPU交付。
2. 非root任意数值UID31011/31012、只读根、drop ALL、无提权的实际镜像smoke：工具路径/
   版本、ip addr/route/ss、ping loopback；若内核组范围不支持无特权ping，报告所需最小条件，
   不默认加privileged/NET_ADMIN/NET_RAW/可写系统根。真实外部ping留联合验收。
3. 系统apt依赖在构建阶段安装；Home里虚拟环境/工具可持久化，系统层不可变。保留既有
   多工作区Agent状态隔离与关闭自动升级，不嵌任何账号/API凭据。
4. 给新环境不可变ID、OCI归档、实际镜像引用、工具清单、复现命令，供W3准备模板新版本；
   旧环境ID/镜像保留，不改旧ID指向，不自动切换运行工作区。

缓存→可信大陆镜像源→官方直连→最后代理；总新增下载≤5MB/s。当前是Debian13，别混用
Ubuntu软件包；APT/npm/Python源分别核匹配。旧10.0.0.180:7890地址未确认在新网可用，
不默认代理、不把token发镜像站。没有必要的依赖就明确阻塞，不伪称镜像完成。
交 `docs/reports/W1-R26.md`。W3权限修订/W4可同时做；W3最终镜像接线等你小交付。
