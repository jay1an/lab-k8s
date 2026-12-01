# R31R：控制服务、公共NAS和真实资源采样已接通

2026-12-02，新加坡时间。用户实际导入R31Q三个镜像，统筹核对新包marker精确引用后完成续接。小轮本地提交；本轮大进展在最后的R31S接口边界收尾后推远端工作分支，不重复询问推送。

## 已实际执行

- 控制服务按Policy→Runtime→Portal更新成功，各Ready=1，镜像分别1bc6f602/d1c59d23/a50d213b，与制品一致。只给Policy增加A/B的公共models/datasets批准，原Secret引用与其它配置保留。
- 正常Runtime投影使A/B实际Namespace storage hard收敛为3PVC/3Gi及3PVC/102Gi；Home仍1Gi/100Gi，原CPU/RAM/GPU/Pod额度保持，未人工修改Quota。
- 公共NAS八对象真实server dry-run通过，随后创建4PV/4PVC，四份PVC均Bound、ReadOnlyMany、Retain，固定NAS子目录`192.168.1.201:/nas/models`与`/nas/datasets`。此前20份个人及其它PVC原UID/spec保持，当前共24份。
- 新模板版本`69d92772-2fa8-496f-a95a-18ea5884b67e`在原模板68050cc3-94a0-4f31-95ba-8cefacb957fd下导入成功并激活；只追加owner批准变量，原环境镜像/default、CPU/RAM/GPU/host参数保持，无Scratch。没有自动更新或重建已有工作区。
- r8-admin、r22a、r22b三个正常OIDC会话身份与Lab角色一致，/me均200、Home均READY。公开Portal build metadata为源513da96，与新制品一致；没有用fixture或假登录。

## 新建临时工作区的真实联合检查

通过r22a正常Coder会话新建`r31-check-9f8498b2`（b2836efb-1ffa-4242-b8fa-4954e2be290c），使用新模板、1vCPU/2Gi、0GPU，指定lab-t4-02。不采用或重启任何原工作区。

- 工作区/Agent真实在线；Pod只引用本人Home、models、datasets三个claim。
- 容器实际UID/GID=31011，用户名路径/home/r22a。只在Home创建本轮专用临时文件，写入/fsync/读回成功并删除该文件；未读取或修改已有个人文件。
- /models与/datasets均可列举、statvfs报告只读；两目录的唯一命名创建探针均返回EROFS(30)。当前目录为空，本轮验证目录可读和写拒绝，未声称读取真实模型内容。
- 工作区直接连接NAS:2049被拒，仍只能经受控挂载使用公共目录；CPU工作区没有/dev/nvidia*设备。
- 正常成员Coder SSH实际执行`workspace-status --format json`成功，证明用户终端PATH可用；owner/workspace匹配，CPU limit=1、memory limit=2147483648。不是用宿主统计冒充。
- Portal实际/usage获得官方Agent新样本且状态fresh：CPU上限1vCPU、内存上限2Gi、gpus_status=none，个人盘实际总量1021313024、已用16777216、可用1004535808字节。首个CPU高利用率来自新环境启动负载，不承诺恒定低占用。
- 临时工作区已通过正常stop/delete结束；另行正常会话确认GET410、usage/reserved的CPU/内存/workspaces均0。个人Home与四公共PVC保留，最终24PVC、0运行用户工作区。

未执行：真实GPU工作区分配/隔离正例、浏览器截图、真实模型内容吞吐测量、NAS写权限变更或旧数据迁移。网页视觉仍待用户查看；不把这些写成已通过。

## 只剩一个小接口边界

统筹读代码时发现/usage在LatestBinding返回nil,nil时直接解引用。使用新独立PG、合成认证会话与随机不存在workspace UUID实跑，HTTP500而期望404（recover处理，服务进程不会全局崩溃）。这不影响上述已登记工作区的真实主链，但新工作区登记前或错误ID可能遇到。

只给原W2 `workers/R31S-W2-unbound-usage.md`，补nil边界与必要目标；无需新worker或重做W5已过配额/NAS矩阵。统筹定向复核并准备必要的小更新收尾，再把本轮R31作为大进展推GitHub工作分支；不擅推main。此刻未推远端，不把所有异常都说成已经修好。

新增操作脚本workspace_template_r31.py与trial_runtime_nas_r31.py只负责现场编排/验收，非产品替代修复。证据在ignored `target/prepare-control-r31q`的checks、nas、template及evidence；新增失败证据`target/review-r31s-unbound/policy.log`。无需重导这三个已上线镜像、重装observer、重做数据库迁移或修改网关。旧R31M包仍HOLD。
