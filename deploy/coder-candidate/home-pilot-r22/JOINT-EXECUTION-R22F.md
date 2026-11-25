# R22F：两个真实测试成员的Home与CPU联调

执行准备目录：`/home/jay1an/coder/development/target/prepare-home-r22f`。原W2/W3小修与原W5复验已通过，中央已合入；本阶段不重打镜像、不下载、不新增worker。以下为**新的真实账号/Home试点范围**，具体确认后由统筹执行，不由worker操作生产。

## 范围

| 测试成员 | 可信POSIX身份（预检无冲突） | Home | 合计额度 | 单workspace规格 |
| --- | --- | --- | --- | --- |
| r22a | UID/GID31011，短名r22a | 1Gi Longhorn RWX | 2CPU/4Gi RAM/2workspace | 1CPU/2Gi RAM |
| r22b | UID/GID31012，短名r22b | 2Gi Longhorn RWX | 1CPU/2Gi RAM/1workspace | 1CPU/2Gi RAM |

均为普通OIDC member、GPU0/scratch0。密码按现有测试规则通过私有0600文件处理，不进Git、命令参数或日志；实际Coder UUID由官方创建/真实OIDC登录核对后填写，准备材料内的合成UUID只用于检查，不能应用。

## 执行顺序

1. 通过现有受保护管理路径调用Keycloak/官方Coder API预建两个新OIDC成员；同名已存在则停下核对，不修改已有用户。复用同版本、仅回环、无provisioner的官方Coder维护入口，正常退出并撤销临时管理会话。生产入口继续OIDC-only。
2. 用现有正常HTTPS OIDC流程登录两个新成员，调用Policy `/me` 让EnsureSubject正常建档；记录Coder与Policy同一UUID。复用 `scripts/review/r14-retry-home.py` 的受限HTTPS来源、CookieJar、form与redirect检查；不跳过TLS/state/nonce、不能用SQL造用户或READY。
3. 以新取得UUID重新导出现场3个webhook/2份VAP，运行 `bin/render-selector-union.py`。先逐对象核对只追加旧+A/B的owner In，保CA/Fail/规则，使用当前resourceVersion保护提交；随后只修改Runtime `--pilot-owners` 为同一并集并等待Ready。检查两个新Namespace实际被全部5项准入选择，旧两owner继续被保护。
4. NAS独立恢复已经实测通过。检查并保存正式 `lab-home-longhorn` class UID/参数，再受控同名删除/重建，唯一新增 `parameters.backupTargetName=nas-main`；准备清单在 `deploy/home-class.json`，不删任何PVC/PV、不改旧Volume目标。Policy `LAB_HOME_BACKUP_TARGET` 接新NAS，等待短暂重启Ready；default旧目标继续保留。
5. 复用现有Lab管理员正常OIDC/CSRF会话，按W2 RUNBOOK精确PATCH两新用户预算；storage角色通过内部正常API注册UID/GID/短名。等待真实NamespaceReady后申请Longhorn Home，让现有Runtime创建PVC、受控初始化并回报READY。6份既有PVC、旧两用户额度/Home、旧目标与兼容路由持续核对。
6. 实查两新PVC/PV/CSI Volume与真实容量、init PVC UID、非root身份和Home状态，确认均指nas-main。没有实际初始化/容量证据不得认定READY；不手改任务/账本/观测、不给Runtime新增Volume写权限。
7. 使用已有批准CPU模板和新成员自己的会话，A至多两个、B一个workspace，各1CPU/2Gi。验证本人跨节点同Home互读；B不能经API、伪造挂载、跨用户share-manager或直NAS RPC访问A数据；B自己的盘可用。必要时短暂cordon一台compute来确定第二个A实例落在另一节点，不驱逐现有Pod，结束在finally恢复原调度状态。
8. 用正常Coder停止/重建验证Home文件保留和Policy资源释放；全部CPU试验结束后停止测试实例，保留账号/Home/证据供网页验收。A手动门户备份必须有nas-main实际Completed及正确成功时间，失败不刷新。自动定时备份本阶段不启用，不将仅有RecurringJob对象当自动成功。

## 已做与尚未做

准备阶段已用真实现场快照验证5个selector及3份补丁server dry-run（合成新UUID，仅验证、不应用）；新class规格以临时名称server dry-run通过；6份既有PVC UID/spec保持、default/nas-main均available。两新姓名和POSIX身份已查无冲突。

原Coder只读服务凭据在预检返回401，统筹已复用既有官方续期入口按原3个read scopes续期7天，Policy恢复Ready、实际读用户API200；未改变用户密码/角色或公开认证设置。这是已完成的服务维护，不需要再次续期。

当前尚未创建新账号、追加实际新owner、改正式class、发起真实Home/CPU试验。准备输入在真实UUID取得后再通过两个preflight；不能应用checks中的synthetic-only补丁。任何失败保留新试点现场并记录，不改旧Home/预算、不批量清卷，也不整段盲重跑。
