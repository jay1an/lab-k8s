# R22F：小修复验接受，真实Home试点已准备

2026-11-26，新加坡时间。已读W2 480e213/b9fcf09、W3 a3dbe08/91cf32d和中央未提交W5-R22F.md；两项接受。按目录合入W2/W3必要前置与小修，没有合入W3历史报告提交中夹带的W5测试。

中央从实际现场重新导出3webhook+2VAP，执行新owner并集渲染，所有5个selector保留旧owner/managed-by，其它规则/CA/Fail保持；3对象的补丁server dry-run通过，使用合成新UUID仅作验证，未应用。A4Gi/B2Gi的统一操作输入同时通过两份preflight，真实UUID仍留待官方账号创建后填写，不把合成值用于部署。

准备目录 `target/prepare-home-r22f` 含PLAN、旧配置快照、正式class新参数清单、统一输入模板与只读证据。正式class规格使用临时名称server dry-run通过；六份既有PVC UID/完整spec保持，default与nas-main均可用。候选新用户名r22a/r22b、UID/GID31011/31012实查无冲突。具体执行/停止条件见 `deploy/coder-candidate/home-pilot-r22/JOINT-EXECUTION-R22F.md`。

预检另发现现有Coder服务RO凭据返回401。统筹复用既有 `rotate_coder_read.py` 官方维护流程按workspace:read/template:read/user:read原三权限续期7天，Policy rollout Ready，实际读取Coder用户API恢复200。没有改用户密码/角色或公开OIDC-only配置；凭据仅内存/受保护Secret，未输出或入Git，临时维护进程与会话已按入口回收。

本阶段会新建两OIDC普通测试账号及1Gi/2Gi Home，追加其5处准入保护和Runtime管理范围，正式Home class为新卷选nas-main，使用至多3个CPU workspace验证共享/隔离/停止重建与手动NAS备份。两控制服务会短暂重启，必要时短暂限制一compute新调度并恢复；旧用户/Home/额度/default/旧备份/兼容路由保留，不迁移旧Home、不启用自动备份。

当前新Home试点仍未执行。具体新增账号/卷/class/范围调整留一次现场确认，确认后按上述完整范围连续执行，不为内部小步骤重复提审批。所有worker本轮关闭，不再派修或重跑旧矩阵；无需新镜像/下载/root导入。
