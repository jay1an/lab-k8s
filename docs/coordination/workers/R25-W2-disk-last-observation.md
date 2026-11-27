# 原 W2：个人磁盘用量最后有效观测

继续原工作树 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`，先同步中央
`integration/review-round6-closeout` 最新已接收源码，不 reset/覆盖既有工作。你只改 Policy。
平台为官方 Coder 2.38.7 + Policy + Runtime + Longhorn RWX 个人盘，NAS `.201` 备份。
用户要求停止工作区后仍知道已用容量；不是改限额，也不是统计 Longhorn 后端物理空间。

现状：`services/lab-policy/internal/httpapi/disk_usage.go` 读已绑定的官方 Agent metadata
`personal_disk_usage_v1`，有 owner/workspace/VolumeName/数值/时间校验，但无持久最后观测。
DTO `PublicDiskUsage` 已有 fresh/stale/unavailable、total/used/available/observed_at/source。
两个 r22a 工作区当前 stopped 且旧 e443 模板，无首份指标。新 e283 模板已有60秒 statvfs；
首份真实采集由统筹另行处理，你不启停工作区、不 SSH/exec/集群/真实库/Secret/部署。

交付：
1. 通过既有存储层持久保存最后有效文件系统观测，按 owner + 当前卷身份隔离；新观测原子地
   替换旧观测，乱序不回退，校验全部通过才写入。不要保存会话凭据。
2. 采集失败、停止/删除工作区、Policy 重启后，仍能返回同一用户/同一卷的最后数值和原始
   observed_at；超过现有新鲜度阈值为 stale，不能给旧值贴 fresh。从无观测仍为 null。
3. 多个工作区共享一盘取最新有效观测，不累加；换卷/身份不符不复用旧盘数据。容量授权始终
   来自 Home quota，观测不改变额度；不用 Longhorn actual size/快照体积冒充文件系统已用。
4. 保留已有超时、RO Coder 凭据和公开字段语义；不加 broad Kube 权限、不后台扫描文件。
   小范围数据库迁移可按现有规范，真实库迁移交统筹。

只测针对性：fresh→停止/无metadata→stale、服务重启读回、乱序、跨用户/换卷拒绝、共享盘不
相加、未采集null。写 `docs/reports/W2-R25.md`：提交、迁移、复现、接口样例与未验证项。
可与 W4 同时开工，尽早交保持现有 DTO 的小契约；不跑历史矩阵/SHA/新镜像下载，不新 worker。
