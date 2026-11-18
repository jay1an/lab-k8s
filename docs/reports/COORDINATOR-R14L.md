# R14L：两名用户Home实际就绪，网页与内核限额通过

2026-11-18，新加坡时间。W1 `df2d676` 已合为中央 `2464889`。**用户已完成终端更新；两名测试用户的Home现在均READY，各100GiB、独立UID/GID/project和Bound Retain PV/PVC。管理员Home另有独立内核get读回证明；实际网页14项检查通过。**

## 实际失败、保留与恢复

前轮主机helper路径/umask目录模式已由统筹修正，真实磁盘accounting/enforcement均true。专用根现为root:root 0755，个人Home实际uid=gid=10000、0700；没有删除文件或重置分配。

正常管理员OIDC/CSRF重试后发现两处实际adapter问题：

- kubectl创建PV成功，但未带JSON输出参数，客户端解析默认人类文本失败，故PVC未继续创建。统筹核对已有PV的owner/manager/Retain/claimRef/CSI server/share/handle与100Gi容量，先server dry-run、再仅创建对应PVC。现在两者真实Bound，不是手写ready。
- 后续正常重试已到NFS读回；导出片段与公开etab均含所需设置，但实际exportfs -v省略正向subtree_check，因此旧校验器误报options differ。临时目录内复制公开etab与本机exportfs，只替换副本默认状态目录后以普通用户运行-v，得到真实格式；没有修改系统NFS或绕过root权限。

三次FAILED任务历史（6dbd…目录模式、369f…创建输出、9f303…导出格式）保留。更新前Home因严格校验保持FAILED；更新后正常任务链报告READY，未改SQL或手动上报READY。数据、UID/GID和绑定持续保留。

## 本轮验收

- **58项存储服务、55项存储工具通过**，保留原恢复/绑定/NFS多用户回归。
- 新3项实际adapter回归通过：真实子进程fake CLI只在显式JSON参数时返回对象；实际exportfs格式通过而显式no_subtree_check仍拒绝；raw queue resize字段传到executor。
- 实际kubectl/实际存储SA/真实API的PV和PVC创建dry-run均返回合法JSON，确认接口与权限；真实导出格式fixture经新校验器验证通过。`target/prepare-home-r14k/evidence/adapter-live-checks.json`。
- 版本化安装包包外--help通过；不重建Runtime镜像、不重下provider/工作区镜像、不旧矩阵/整包SHA。

## 实际更新与验收

用户在私有包 `target/prepare-home-r14k` 执行 `--phase update --execute`，已安装 `/opt/lab-storage/releases/r14l-2464889`。仅停止/启动候选executor与runner，保留tunnel、共享NFS、现有配置/凭据/注册表/目录/PV/PVC。特权quota helper继续固定在已验证的r14k真实路径，避免current符号路径问题。

管理员正常OIDC/CSRF接口重试生成任务 `aa9d749b-0f4c-464c-bb39-7437823d164f`，后台完成并报告READY。主机步骤独立读取内核project 100000，硬限制为107374182400 bytes。`evidence/home-ready.json`、`host-executed.json`和`executor-updated.json`均已核对。

随后统筹在真实管理员页面为成员点击“配置Home”，实际POST 202；页面在不手动刷新的情况下自动达到READY。实际绑定如下：

| 账号 | UID/GID | project | 实际上限 | 卷 |
| --- | --- | --- | --- | --- |
| r8-admin | 10000/10000 | 100000 | 100GiB | Bound，Retain |
| r8-member | 10001/10001 | 100001 | 100GiB | Bound，Retain |

两者NamespaceReady均true，两份NFS导出同时存在，PV claimRef UID与实际PVC UID相符。原12PV/12PVC的UID/spec/Bound状态全部保持；只新增两对Home卷。原六个候选服务均1/1，三个存储unit active，两用户24CPU/64GiB/3工作区/100GiB预算保留。

实际HTTPS浏览器检查：管理员6项、成员与管理操作8项通过。覆盖原身份/角色、设定及实际100GiB、真实POSIX绑定、成员Home创建及自动刷新、成员自己的存储视图、普通成员请求管理员接口403、无管理员配置按钮、无页面JavaScript错误；没有TLS跳过。截图与结果位于包内 `evidence/{admin-home-ready,member-home-admin-ready,member-home-ready}.png`、`browser-home.json`、`browser-member-home.json`、`two-homes-ready.json`。

## 到期凭据维护

复查确认原Policy只读Coder凭据将在本日15:03:46 SGT到期，已用同版本官方Coder的临时本机回环管理实例及原维护账号，通过官方API续期7天，更新对应Secret并等待Policy滚动就绪。主入口OIDC-only参数始终保持，不重建身份或赋予普通成员owner；临时实例无provisioner并已退出。两次诊断登录因201/200预期差异产生的会话已逐项核对、通过官方删除接口撤销；正常维护会话也已logout。

真实数据库只读核对：新凭据精确scopes为 `[workspace:read, template:read, user:read]`，到期2026-11-25 14:54:30 SGT。凭据值仅在内存和已有Secret，未进入Git/输出；源码入口 `deploy/coder-candidate/platform/r14/rotate_coder_read.py` 默认只计划。私有证据 `coder-read-renewed.json` / `coder-read-expiry-after.json`。后续需要在到期前轮换，不能把本次7天试点凭据当永久配置。

所有worker本轮关闭，无需新worker。下一阶段复用缓存模板/镜像，完成两owner限定准入、CPU工作区实际挂载和创建/停止/删除保留文件、越额与越权拒绝，再验终端/IDE。Home已用容量仍为unknown；未做百GiB填盘、受控小额度EDQUOT、实际客户端挂载或容量扩缩容实测，这些不能写成已通过。Root和主机步骤仍由用户终端执行；旧数据、账号、预算、网关和Runtime保持。
