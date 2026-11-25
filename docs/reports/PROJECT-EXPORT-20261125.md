# 2026-11-25 项目源码与进度导出

## 当前完成情况

- 官方 Coder、独立 OIDC 身份服务、中文门户、Policy、Runtime、资源采集服务已在试点集群运行。
- R21U 两后端修订已发布，连续两个真实观测周期通过，最新业务验收见 COORDINATOR-R21U-LIVE.md。
- Longhorn 1.13.0 已部署：两计算节点 /data/longhorn 存放卷，控制节点 /data 充当临时 NAS。RWX 跨节点读写、真实 ENOSPC、在线扩容、NAS 备份与独立恢复已验证。
- 真实用户原 Home 尚未迁移到 Longhorn。下一阶段是用户 Home 初始化、门户申请/审批/备份与跨用户权限，以及登录态工作区历史 API 验证。全部 worker 暂停。
- 用户授权强制停止唯一旧 CPU 工作区；其 Deployment/Pod 已停止，Home PVC/数据保留。Coder build 状态未按正常 stop 更新，硬件升级后应通过 Coder 正常 stop/start 产生新 build。

## 本次停机的实际状态

用户执行关机脚本后在 t4-01 停止容器阶段中断。导出前只读检查：control Ready，t4-01 NotReady/SchedulingDisabled，t4-02 Ready/SchedulingDisabled。这不代表三台都已关机。关机入口及恢复步骤见 HARDWARE-SHUTDOWN-20261125.md；本次导出不继续执行关机。

## ZIP 内容与使用

- source/：中央工作区当前全部 Git 跟踪文件的实际内容，以及十份未提交的 W5 R21 报告；源码、部署清单、契约、测试、统筹提示词、历史报告均保留。
- workers/：原 W1–W4 最新各自负责范围的源码和 R21 报告，单独留存，不能直接覆盖中央已验收源码。
- progress/：导出说明、源码定位及经过筛选的集群状态概要。
- 保留源码中已跟踪的离线 Node 依赖；不另外复制镜像大包、node_modules、构建缓存、数据库、个人 Home、Secret、私钥、.kube 或 .git 历史。
- source/ 为当前已集成基线；恢复开发先读其中 AGENTS.md、docs/STATUS.md、docs/reports/COORDINATOR-R21U-LIVE.md 和本记录。硬件升级后先恢复控制节点与 /data 真挂载，再恢复计算节点及调度。
- 包只用于保存源码和工作交接，不作为用户磁盘或数据库备份。无额外 SHA 清单。

Mac 10.0.0.180 的 SSH 可达，但从控制节点发起的当前 SSH 身份认证未通过，不能宣称文件已经写入 Mac 桌面。如认证仍不可用，在 Mac 终端用 scp 从控制节点取回 ZIP 到 ~/Desktop/。
