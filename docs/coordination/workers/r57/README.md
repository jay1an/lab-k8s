# R57 个人镜像与 R56 易用性修复

中央 /home/jay1an/coder/development，产品起点 fd1cf31d935937e98b91e99b4a124933ac22f593。先看自己工作树的 git status --short、git log -1，再读中央 AGENTS.md、CONTRIBUTING.md、docs/STATUS.md、docs/reports/COORDINATOR-R56-STUDENT.md、COORDINATOR-R55-REVIEW.md 和本目录本人文件。各自在原工作树原分支工作，中央及他人目录只读。按路径 git diff fd1cf31d HEAD -- <负责路径> 检查差异。若落后，只在自己的干净负责路径上单独提交必要的基线同步，或在个人临时目录用 git archive fd1cf31d 导出基线叠加本轮增量验证。禁止整树同步、重置、清除或夹带他人文件。发生冲突报告路径并继续独立部分。

每人交付可运行产品代码、测试、必要的配置与 docs/reports/W编号-R57.md。产品、报告分开本地提交，回复起止提交号、增量文件、复测命令、通过/失败/未测范围、部署顺序和回退。各自只写本人报告，不改中央 STATUS、共享任务或别人的契约。禁止 sudo、真实账号、真实集群、NAS、生产数据库、操作宿主容器运行时、推送和对外发布。使用临时数据库、回环服务、小型自制镜像样本和本地缓存。模拟结果明确标注。无须等待其他人即可按以下合同实现，接口冲突写入报告，不自行切换另一套协议。

## 第一轮冻结接口

1. W2 维护中心状态、鉴权、管理员操作与准入。W3 在内部处理制品。W1 处理兼容运行验证、节点准备和模板。W4 仅调门户同源 API。默认关闭个人镜像开关，保留 R55 两个 CPU 和一个 T4、原环境申请、现有工作区和额度。R56 表单和审批修复独立可用。不开任意镜像直跑，不在工作区暴露 Docker socket、宿主权限、仓库密钥。先支持 Linux amd64 单镜像 Docker save tar、OCI archive 和允许列表仓库的公开 repo:tag 或 repo@sha256 引用。私有仓库认证、Dockerfile 构建不属本轮。入口传仓库引用，不接受任意下载 URL。
2. W2 对外根路径 /api/v2/lab/platform。POST /personal-images，JSON {name,pool,source,size_bytes?,reference?}，pool 为 cpu 或 gpu-standard，source 为 upload 或 registry，前者需正整数大小，后者需 reference。返回 201 单项。GET /personal-images 返回 {items:[...]} 本人，GET /personal-images/{id} 返回单项。单项 {id,name,pool,source,status,visibility,offset,size_bytes,created_at,digest?,reason?,jupyter?,environment?}，id 为服务端 UUID，offset 为下一字节，时间 RFC3339。visibility 为 private/public。普通成员不见其他私有项、内部地址、凭据。状态 uploading → checking → pending → preparing → ready，仓库从 checking 开始。失败 failed，拒绝 rejected，撤销 revoked。返回短可操作原因。失败可 POST /personal-images/{id}/retry，取消或撤销本人私有项用 POST /personal-images/{id}/revoke，正文 {}。历史版本不可原位换内容。
3. W4 → W2 PUT /personal-images/{id}/chunks?offset=N，application/octet-stream，8 MiB 顺序分块，尾块可短，X-Chunk-SHA256 为本块小写 hex。200 返回 {offset} 已持久化进度，重复同块安全，冲突 409 后重新 GET 对账。POST /personal-images/{id}/complete 正文 {}，服务端核对实际全长与摘要。修改请求沿用现有 CSRF、Idempotency-Key 与错误格式。对外动作成功返回 200 最新单项。W2 鉴权后限长流转 W3，禁止整包入内存/数据库。刷新重选文件核对已传内容，避免不同文件误拼。
4. 管理端 GET /admin/personal-images 返回 {items:[...]}，附 owner_id、owner_label、checks 数组（{name,ok,message}），审核显示完整不可变 digest。POST /admin/personal-images/{id}/{approve|reject|publish|revoke} 正文 {digest,reason}。批准仅私有，准备成功才 ready，仅 ready 可显式公开。拒绝和撤销必填原因。管理员公开前明确确认内容将对全体可见，撤销后拒绝新建与重启，不强停已有会话。上传者须在发起时明确同意才可公开，新增可选 allow_public 布尔字段，默认 false，创建与管理端详情共用。学生不能自行发布。管理员审核不能跳过检查。
5. W2 → W3 内部 /v1/artifacts/{id}，使用独立服务身份 Bearer，生产走受保护通道，禁止门户直连。PUT 根路径幂等建立 {owner_id,pool,source,size_bytes?,reference?}，PUT /chunks、POST /complete 与外部相同，GET 根路径查询进度，POST /retry、POST /revoke 正文 {}。除块外返回 {id,status,offset,size_bytes,digest?,checks?,reason?,jupyter?}。W3 状态 uploading/checking/verified/failed/revoked。verified 仅表示静态检查成功。GET /content?digest=... 输出只读、按指定 manifest 摘要固定的 OCI archive，仅授权给 W1 作业。digest 始终为 sha256: 加 64 位小写 hex 的规范化 linux/amd64 manifest 摘要，区别于文件 SHA 和镜像 config ID。
6. W2 → W1 离线作业接口，W1 提供一个可执行命令 r57-image-job，stdin 单个 JSON {action,id,digest,pool}，action 为 probe 或 prepare，stdout 仅单个 JSON {id,digest,ok,checks,jupyter,image_ref?,nodes?,reason?}。失败非零退出。W2 交付独立低权限任务进程，轮询 W3，调用配置的固定命令并回写，避免 Web 进程拥有节点权限。W1 命令作为受限客户端，实际节点操作通过受控执行端，仅接受 W2 已批准的准备任务并复核状态，禁止通用远程命令。probe 在隔离环境验证后才能 pending，prepare 仅审核通过后触发，返回 lab.local/personal@sha256:... 和已验证节点名数组。首版要求模板可调度的全部目标节点就绪才 ready。核对 id、摘要、时效、状态与节点集合，重复/延迟结果不可复活撤销项。W1 与 W2 联调时由中央装配配置和模拟端。
7. GET /workspace-images 延续 R55 items，个人或推广项新增 kind=personal、personal_image_id、visibility，environment 为 pi- 加去连字符的小写 UUID，default=false。仅本人 ready 及公开 ready 可见，同一项去重，CPU 空型号数组、0 卡，T4 沿用型号和额度上限。门户对个人项跳转原模板，使用 param.personal_image_id=<UUID>，不传 param.environment，保持 GPU 型号和数量；官方项保持原逻辑。活动模板须支持新增 immutable 字符串参数 personal_image_id，默认空。禁止把私人选项写成全局枚举。W2 从可信 Coder build 参数与 owner 解析，helper 对个人项额外返回字符串 personal_image_id、personal_image_ref、personal_image_jupyter（true/false），W1 校验后覆盖官方默认镜像并同步实际环境摘要及 Jupyter。个人项若缺可信响应必须拒绝，不能退回默认。旧模板和空 ID 兼容。W2 确保模板/池/型号/卡数、所有者和镜像状态匹配，旧版模板不展示个人项。禁止将用户传入的 image_ref 作为 Pod 镜像。
8. R56 审批沿用 POST /admin/requests/{id}/approve。可选新字段 gpu_limit_change 为 {pool,expected,desired}，仅显式勾选才传，expected 为当前对应池整数上限，desired 为批准本次所需最小新上限。上限是持续设置，授权仍按期限。冲突或未显式调整且上限不足时返回 409，details 含 reason=gpu_limit_required 或 gpu_limit_changed、pool、current、required。禁止静默增额。若旧服务不支持，保留原审批与单独管理入口。W2 给出真实请求响应 fixture，W4 用同形测试。

## 合流

各工首轮并行。第二轮按 W3 制品 → W1 probe → W2 审批 → W1 prepare → W2 目录与准入 → W4 页面联合验收，先隔离环境和两个合成用户，再由统筹安排真实单账号小镜像试点。检查直连 Coder、审批并发、重启、撤销、清理、已有模板和三项官方环境回归。生产开关、资源和保留周期由中央确认，本轮任何 worker 不上线。

## 跨端补充

- W3 给 W2、W2 给 W4 的单项 GET 在 uploading 且 offset>0 时均带 chunk_hashes，按块顺序列出已持久化块的小写 SHA-256 hex，限本人/相应服务身份。W4 重选文件按块核对并复用同一上传 ID。W2 同步 W3 权威进度，禁止相信浏览器单方进度。
- W1 受控执行端以独立服务身份向 W2 GET /internal/r57/jobs/{id}?action=probe|prepare&digest=... 确认当前作业。此路径从服务根开始，仅内部可达，不挂学生路由。W2 返回 {id,action,digest,pool,nodes,expires_at}，仅当前有效租约及匹配阶段可读，其他拒绝。W1 开始及提交准备结果前复核。W3 制品只读凭据与写入凭据拆分。各服务的鉴权材料仅从受保护配置注入，不写入命令行、fixture 或日志。
- W2 对外 GET /personal-images/capabilities 返回 {enabled,chunk_bytes,max_bytes,registries}，registries 为允许的仓库前缀数组，chunk_bytes=8388608。未开、404 或不可用时 W4 保留原环境与申请功能，不显示可误操作的新入口。个人镜像 API 的字段采用蛇形命名，未知状态不放行。W2 给 W4 的样本放 contracts/r57/，W4 不改此目录。
