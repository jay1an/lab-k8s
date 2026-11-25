# 原W3：真实用户Longhorn Home联合执行包

现在开始，与W1/W2并行。沿用 `/home/jay1an/coder/worktrees/w3-round6-joint` 原分支；3eb2cb9/7a04661已验且上线，不重做R21U。先读中央 `/home/jay1an/coder/development/contracts/R22-NAS-HOME-PILOT.md`、当前network-current.json。只改 `deploy/coder-candidate/home-pilot-r22/` 新执行材料、必要Runtime接线阻断及自己报告，不能整库merge回覆盖中央/W1/W2。

1. 制作默认只读、分阶段的具体操作包：取得W2两个新成员的真实可信UUID/UID/GID/短用户名及批准额度；保留旧owner，再**追加**新owner到Runtime管理范围/准入namespace selector；新Namespace→RWX Home PVC→受控初始化→真实READY→复用现有批准CPU模板创建workspace。缺真实输入拒执行，不回退示例、全群selector、临时放宽准入或SQL改READY。新用户A/B容量1Gi/2Gi，不改原两用户100Gi或占用账本。
2. W1先给nas-main/test class小handoff，你先准备不依赖它的步骤；最终接入其真实Volume.spec.backupTargetName证据。Home仍用lab-home-longhorn，不能随便换class触发现有精确校验；W1的同名class切换计划只在NAS独立恢复通过后由统筹执行。Runtime对LH Volume仍只读，不新增写权限、不直接patch真实卷来补目标。
3. 真实联合验收步骤要覆盖：A两个workspace分别两compute共用Home、停/重建其中一个保留文件且另一个可用；B不能在API/模板/挂载或直接NFS RPC读A Home/新NAS备份目录；同A可访问、B自己的盘可用。标准非root UID/GID、PVC owner和不可伪造labels保持。对旧/新IP的NetworkPolicy，仅准备必要差异；新owner是精确追加，不覆盖旧保护、不放整段LAN、不开任意hostPath/privileged。NAS共享临时*(rw)不能成为绕过隔离的理由。
4. 备份：在新用户Home真正指向nas-main后，从正常门户API手动备份→真实Completed→上次成功时间；失败时成功时间不变。现有自动RecurringJob按已有实现验实际卷选择关系，未到时间不假称自动备份成功。不要因新NAS重写已有备份引擎。
5. 只准备本机/协议定向验证；交可审阅具体清单/动作/停止条件/小ref及 `docs/reports/W3-R22.md`。账号创建、CPU试验Pod、class重建、导入/发布或网络变更一律未执行写明。新镜像仅必要产品阻断时才提出，不重建已过门户、不重跑R21存储/认证/GPU或额外SHA。

不sudo/SSH/真实API/集群/库/Secret/NAS/用户文件，不下载，不新worker。W2先交输入、W1先交target，你最后组合；原W5等三方齐验，统筹和用户负责现场与真实网页。
