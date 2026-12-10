# R41 实卡复验与上线准备

上线候选为中央 `integration/review-round6-closeout` 的 `86bddf1b26bfd6adce3c4a7a8bf4c10e59491c8b`。在固定版 `6f58085` 上合入已验收的六个 Policy 和 Runtime 提交。试验和打包均使用该次合流的源码。

## 实卡复验

在 `lab-t4-02` 串行检验两种场景。继续使用独立官方 Coder、Policy、临时 PostgreSQL 与专用命名空间，测试探针调用正式 Runtime 到期处理器和真实 Kubernetes Pod 观测。使用真实工作区及 build ID 在试点账本登记预留。账本释放通过 Policy 的观测与释放 API 携带真实 Pod UID，普通用户门户和生产模板未参与此次启动。

| 场景 | 2026-12-11 新加坡时间 | 结果 |
| --- | --- | --- |
| 双卡工作区混用一张基础卡和一张临时卡 | 04:25:56 到期，04:26:02 观测到 Pod 退出 | CUDA 在两张不同 T4 上通过。只创建一次 Coder stop，Pod 整体退出后才释放预留，随后的逐卡采集确认两张卡均空闲。 |
| 基础卡工作区提前释放 | 04:26:53 基础工作区 Pod 退出且预留释放，04:27:52 借卡授权到期 | 借卡工作区在基础卡归还后继续运行，借卡数仍为 1。到期核验看到其他工作区占用基础卡为 0，仍对借卡工作区发出一次 stop。04:27:57 观测到 Pod 退出，随后释放预留并确认 GPU 归还。基础工作区没有新增停止构建。 |

两次均保留了停止后的 Coder 工作区记录，直到试点清理。试点命名空间和临时数据库已清理，四张 T4 均恢复空闲。证据在 `target/review-r41-extensions.wRC4l7Wz/`，分别见 `double/trial.log`、`early-release/trial.log` 及各自 `physical-expiry.log`。

## 发布候选

产物目录 `target/prepare-r41-86bddf1.zWQWSb7z/`。其中 `images.json` 记录控制节点所需的 Policy、Runtime 和 Portal 三个 OCI 镜像。三个镜像均通过 Linux amd64、源码版本和非 root 运行检查。导入工具的只读预检通过。三个现有 Deployment 的镜像变更均通过服务端 dry-run，结果见 `checks/kube-dry-run.json`。Portal 按现有公有证书域名构建，继续使用现有登录和退出配置，22 项目标测试通过。实际 Portal 首页和 OIDC discovery 在准备期间均返回 200。

隔离 PostgreSQL 实测旧 Policy 启动得到 schema 29，新 Policy 启动迁移至 schema 30，将进程换回旧 Policy 后仍可健康就绪并读取 Runtime desired-state，schema 保持 30。日志 `checks/migration-compatibility.log`。发布前仍需对真实 Policy 数据库做可恢复备份。回滚以恢复已记录的旧镜像为主，保留添加的 schema 30 列。

## 发布窗口顺序

1. 保持共享 Runtime 自动停止关闭。检查四卡及活跃 GPU 账本，核对现有 Deployment 仍是预检基线，并完成数据库备份。由控制节点管理员导入三个候选镜像。
2. 顺序更新 Policy、Runtime、Portal。每次等待服务就绪并检查下一层 API，最后验收中文门户、登录退出、成员权限、资源、工作区和个人盘。继续使用现有身份配置、工作区模板和节点镜像。
3. 自动停止先作为独立试点进程发布。为一个测试账号签发专用 Policy 到期凭据和本人 Coder 写凭据，按 W3 渲染入口固定 owner、workspace 和当前 build。实际凭据的身份和拒绝范围外访问通过后，才启动试点停止器。扩大到其他账号前需确认其到期停止权限与接线。
4. 失败时先停独立停止器并撤销试点写凭据，再按 Portal、Runtime、Policy 的逆序恢复旧镜像并复核服务与会话。已有工作区和个人盘保留。

本次只准备上线，现网未导入候选镜像、未更新 Deployment、未启用自动停止。
