# R46 论文资料归档与双向导航 · 并行开发约定

中央基线 d8d6d7ca。本文是四个任务共用的第一轮接口和验收基准，尚未上线。每个 worker 只改自己工作树。原树与中央历史分叉，沿用原 HEAD，禁止整树合并、重置、切分支或清理他人文件。直接读取中央文件作为参考，缺少的新增子目录自行建立，只提交分配的文件。中央按路径合并增量。

## 使用过程

- 一篇论文一份长期档案。准备投稿、已投稿、已录用、已发表、撤稿或终止是发表状态。与草稿、待审核、退回、待接收、已归档、归档失败的流程状态分开。未发表允许归档，已发表要求发表日期，不区分会议/期刊，不纳入毕业论文。
- 学生选择已绑定导师，填写标题、全部作者、发表状态，提交人自动填写。刊物或会议、DOI、项目编号、备注按需填。模板目录为 01-论文材料、02-原始数据、03-处理后数据、04-实验代码、05-模型与参数、06-实验结果、07-投稿与录用材料、08-其他材料。允许增加目录，空项可说明不适用。支持整目录、批量和续传。至少有一份论文材料，缺科研数据或代码须说明原因。未完成的上传不得静默遗漏。
- 草稿仅本人编辑，提交后冻结本次内容与元数据。仅当前指定导师和归档管理员可审核，禁止自审。退回须填写意见并通知本人，保留记录，修订后重新提交。导师确认的必须是看到的那一版。回执校验通过才显示已归档，另列独立备份状态，禁止把同 NAS 副本或任务入队显示为异地备份成功。更新生成新版本，保留旧版本，学生离校后继续保留档案。
- 每篇以内部 ID 关联。归档编号首版通过时分配 LAB-归档年-流水号，后续不变。按首次归档年、导师稳定 ID、论文 ID、版本组织。发表年份独立筛选。禁止以姓名、标题或浏览器路径构建物理路径。旧版只读保留，绝不自动公开给所有教师。默认关闭新版写入，中央验收后切换。严禁迁移、覆盖或删除现网文件。
- Keycloak 维护姓名、账号及角色，Nextcloud 读取同步显示名，登录账号不变。姓名非唯一，映射沿用 issuer/sub 对应的 Nextcloud UID。账号目录维护师生关系，与全部作者文本分开。支持多导师候选，每篇仅选一个当前审核人，管理员可审计地改派。教师只看分配给自己的提交。管理员 r8-admin 通过受信角色拥有全档案管理权限，不硬编码用户名。学生与教师双角色按对象授权。缺姓名允许草稿，正式送审前补齐提交人和导师姓名。历史记录保留当时姓名和稳定 ID。
- Documents 若存在属于个人文件，默认留在 NAS 私人空间。模板、草稿、审核快照、正式档案均在独立私有空间。选择个人文件时只复制经本人授权的选中项，禁止共享整个个人盘。公共 datasets/models 只读，导入须验证读取权限并固定版本和摘要，不能只保存可变链接。工作区直连导入后续单独评审。
- 门户 https://coder.lab.apple1ab.site/lab/ ，网盘 https://cloud.lab.apple1ab.site/ ，论文 /apps/lab_papers/ 。沿用 SSO、Nextcloud 顶栏/导航/主题/文件管理习惯。门户只调整入口、帮助和相关状态。禁止修改核心、替换整站主题或使用带认证参数的跳转。

## 互相对接

应用根 A = deploy/coder-candidate/r45/thesis/lab_papers，命名空间 OCA\LabPapers。W2 独占 appinfo、控制器和业务服务（W3 子目录除外）。W4 独占新增 templates/workspace.php、js/r46、css/r46 和独立返回门户应用。保留旧模板。W3 独占 lib/Identity 和 tests/r46_identity。W1 独占 deploy/platform/nextcloud/paper_archive。隔离测试使用同一份模拟数据，不向别人的目录写文件。不得将测试授权或模拟回执带入生产。

1. W3 提供 Identity\Directory（可由 Nextcloud 容器按类型注入）。profile(string $uid): array 返回 {uid,name,login,named,student,teacher,admin,active}，advisors(string $studentUid): array 返回精简的 {uid,name,login} 列表，canReview(string $actorUid,string $ownerUid,string $advisorUid): bool，assign(string $adminUid,string $studentUid,array $advisorUids,string $reason): void。操作人从服务端会话获取，W2 再查对象范围和版本。W3 提供管理员维护关系的服务和隔离测试，W2 负责 HTTP 接口，W4 负责呈现。
2. W2 用 Nextcloud TemplateResponse 渲染 workspace，传入 apiBase、requestToken，W4 安全转义。apiBase 指向 /apps/lab_papers/api/v2，支持部署前缀。成功 JSON {data:...}，错误 {error:{code,message}}，下载为流。GET /me → {profile,advisors,capabilities}，GET /papers?scope=mine|review|all → {items,total}，GET /papers/{id} 返回详情。POST /papers 创建，POST /papers/{id}/{save|submit|return|approve|revise|reassign} 带 revision，退回/改派带 reason。详情字段 id,revision,version,number,title,authors,owner,advisor,publicationStatus,publishedAt,venue,doi,project,notes,missingReasons,state,files,history,actions,backupStatus。人员简表同上。状态值依次 planned/submitted/accepted/published/withdrawn 和 draft/review/returned/queued/archived/failed。角色能力和逐篇 actions 由服务端给出，服务端仍逐请求检查权限。
3. 文件在 /papers/{id}/files 下，GET 列表，POST /mkdir、/rename、/delete、/import、/init、/chunk、/complete，GET /download?fileId=...。init 返回 uploadId,chunkSize,offset，重复相同请求可续传。chunk 使用二进制及 uploadId、offset 查询参数，返回确认 offset。complete 复核长度和摘要。文件条目用 fileId,path,size,sha256,isDir。管理员 GET /directory，POST /assign，GET /export 导出台账，POST /exports 创建受限批量导出，GET /exports/{id} 取进度。过滤和分页沿用列表条件。W2 在自己的测试目录提供 JSON 样例，W4 先按本约定模拟，缺项记入报告，中央统一复核。
4. W2 与 W1 在 nextcloud-data/lab_papers_v2 下交接。queue/<paperId>/v<version>/ 含 manifest.json、files/<相对路径>、READY。整批同卷原子发布，最后可见。UTF-8 JSON 字段 schema=2,paperId,version,number,archiveYear,owner,advisor,approvedBy,approvedAt,metadata,files。paperId 为 32 位小写十六进制，version 正整数，archiveYear 是新加坡时间首版归档年，人员简表同上，时间 ISO 8601 含时区。files 非空数组项 {path,size,sha256}。READY 为原始 manifest.json 字节的小写 SHA256 加换行。W1 仅消费，不更改提交。受保护的 manifests/lab-papers-v2 下独立保存 by-year、events、receipts，沿用只读 /paper-receipts-v2/<paperId>/v<version>.json，字段 schema=2,paperId,version,number,manifestSha256,archivedAt,fileCount,totalBytes,status="archived"。回执只证明归档，独立备份另凭验证记录。失败记录单列，重试同内容幂等。路径均为逻辑约定，现场挂载和作业由统筹负责。
5. 先并行提交可独立验证的代码与测试，无需等待其他人。W2 在隔离测试中用 W3 约定的替身和 W1 样例，W4 用 W2 模拟数据，测试专用替身不得用于生产。中央按 W3、W1、W2、W4 合流，在隔离 Nextcloud 34 上跑真人角色模拟、回退、断电续传、并发、历史兼容和备份恢复，再安排上线。独立备份目标尚未核实，禁止假定已有第二存储设备。
