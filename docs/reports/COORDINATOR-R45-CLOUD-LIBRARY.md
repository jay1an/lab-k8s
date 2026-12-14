# R45 统一账号、公共资料与论文归档

2026-12-14。中央 /home/jay1an/coder/development，基础提交 b52944c4。以下按用户最新要求覆盖早期“只有资料管理员可上传”的设想。

## 现场结果

- 用户在控制节点完成与 Coder 相同的内网和 Tailscale 访问范围切换。两个本机来源检查均通过，4 个旧普通账号停用，旧管理员及试点账号保留。用户随后用 r22b 到达授权拒绝页。原因是当时仅有 R44 试点具备学生组资格。
- 已比对 r22a、r22b 的 Keycloak UUID、用户名、已验证邮箱及原 Coder 开通记录，只加 /lab-students。第二次运行 nextcloud-r22.py 显示无待处理项。两者均由真实 Chromium 先登录 Coder，直接打开 cloud 根路径，无需再次输入密码，核对同一身份、唯一学生组、无管理员权限、WebDAV 根目录 207。仅 R44 早先验证了个人盘临时文件读写。后续教师和管理员授权见下。
- 两个目录各有两个现有 NFS CSI PV，server 为 192.168.1.201，share 为 /nas/datasets 或 /nas/models，挂载参数 ro。控制节点 /mnt/nas 是 192.168.1.201:/nas，两个目录 owner 99:99、0755。不得把 NAS 根映射给网盘。未向公共库写入任何数据。
- 现场 research-archive-watch、backup、verify、security 定时器均存在，最近一次服务结果 success。watch 描述为暂存转不可变归档。尚未确认老师批准与自动归档的触发边界。旧账号和资料暂停永久删除。已有外部挂载和两个共享文件夹不直接授予学生组。现场盘点命令 sudo -v && /usr/bin/python3 -I scripts/operations/nextcloud-storage-inventory.py，仅输出挂载边界、授权关系摘要和定时器状态，不列出文件。
- 学生对公共库可读和提交新内容，上传完成后自动发布，发布同名冲突必须保留原件，禁止普通用户覆盖、改名、移动、删除及通过共享间接取得写权限。论文不进入公共库。学生只能提交和查看本人论文；教师统一归档，正式归档继续使用既有归档服务和保护措施。学生提交不得直接触发最终归档。

## 教师及管理员边界

用户明确要求创建教师测试账号并让 admin 具备全部业务操作权。新建 r45-teacher 的 Keycloak 身份和 Coder OIDC 账号，已用独立会话核验 Coder、Policy 和 Nextcloud。教师仅授予 /lab-teachers，未发放计算资源。凭据仅存于本机权限 0600 的私有记录。已核验 r8-admin 的平台管理身份及 Coder UUID，显式授予其 /lab-teachers、/lab-nextcloud-admins 和 /lab-library-admins，核对 Nextcloud 派生 UID 和教师组。此时尚未授予 Nextcloud 本地 admin。

由操作者执行 sudo -v && /usr/bin/python3 -I scripts/operations/nextcloud-roles.py --apply。该命令核对两个独立 subject、网盘用户后端与角色，为 r8-admin 显式加入 admin 和 lab-library-admins，确认 r45-teacher 仍只有教师组，再运行上述只读盘点。授予步骤在隔离实例重复执行通过。命令不删除本地应急管理员，不改旧挂载权限。网盘管理组不自动获得旧共享目录，后续单独检查 ACL。业务管理员可管理资料发布和论文归档，不能解除不可变档案的存储保护。

## 可直接发给 W1 · Nextcloud 公共库与自动发布

沿用 /home/jay1an/coder/worktrees/w1-platform-storage 的 e069412d。中央 /home/jay1an/coder/development b52944c4，现场 Nextcloud 34.0.6、user_oidc 8.13.0、files_external 1.26.0，学生组使用 sha256('1_0_/lab-students')，教师同理，实际 ID 从 provider 读取。独立做 deploy/platform/nextcloud 下的公共库产品实现、测试与部署候选。与 W2、W4 并行，无需等待。不要改他们的文件。目标是学生从 cloud 文件界面浏览 datasets、models，直接提交新文件（也可使用明确命名的独立上传目录），完整上传后自动发布到对应 NAS 库，无需审核。工作区 /datasets、/models 已分别只读使用 192.168.1.201:/nas/datasets、/nas/models，必须同源。仅这两个子目录可以对网盘公开读取，独立受控发布过程负责新增；不授予普通用户修改、删除、重命名、移动、覆盖和转授权能力。发布需原子拒绝冲突，处理同名并发、上传分片与中断、目录层次、异常重试及刷新可见性。不要使用可写外部挂载直接充当只新增库。不能暴露半成品、论文、备份、个人数据或整个 NAS，不改现有归档及工作区。只用合成目录、回环实例和临时账号，禁止现场写入及 sudo。复用中央 target/review-r45.Q8MXYK2w 依赖，在独立临时目录验证实际 WebDAV 新建、冲突、已有文件 PUT/DELETE/MOVE/COPY 拒绝、跨用户读取、工作区只读视图、新旧字节不变与大文件。交独立提交、可复跑测试命令、部署与回退、docs/reports/W1-R45-LIBRARY.md。真实 NAS 语义与挂载由统筹验收。

## 可直接发给 W2 · 统一身份及毕业论文权限

沿用 /home/jay1an/coder/worktrees/w2-round6-auth-evidence 的 e36b0cd4。中央 /home/jay1an/coder/development b52944c4，参照 scripts/operations/nextcloud-pilot.py 和 nextcloud-r22.py。与 W1、W4 并行。只在 deploy/coder-candidate/r45 及对应测试、报告实现。解决 r22b 同类开通遗漏：把实验室普通成员资格与现有 Keycloak /lab-students、/lab-teachers 的开通、改组、撤权、回读核验衔接，按不可变身份关联，不按同名自动绑定旧资料。不能把平台管理员直接当老师或网盘管理员。现网仅 r8-admin 获得用户明确指定的教师、资料管理、站点管理权限，需支持其查看全部论文、归档与管理，r45-teacher 仅有教师权限。Nextcloud 当前 34.0.6，user_oidc 8.13.0，groupfolders 22.0.7。实现隔离可运行的论文提交流程，学生能提交和查看本人的论文，不能列出、分享或读写他人论文，不能自行归档。明确授权的老师可查看待交材料并统一归档。对接旧归档流程用独立模拟接收目录，教师确认后才进入已有 watcher 的暂存入口。旧存档保持不可变，不得直接复用全组可见的共享文件夹。禁止执行现场任务、sudo 或读取个人资料。真实 watcher 对接等统筹的脱敏盘点，先交隔离功能。验证两个学生、老师、仅平台管理员、撤权后的旧会话及应用密码、重复归档、失败重试；测试需覆盖 WebDAV 和网页实际请求。交独立提交、复跑命令、授权及回退边界和 docs/reports/W2-R45-THESIS.md。

## 可直接发给 W4 · 中文门户网盘入口

沿用 /home/jay1an/coder/worktrees/w4-round6-joint 的 963f7634。中央 /home/jay1an/coder/development b52944c4。独立修改 web/lab-portal 对应入口及测试，与 W1、W2 并行。真实入口 https://cloud.lab.apple1ab.site/ 已在 Coder 统一身份下验证，学生在门户应能找到清晰的“实验室网盘”入口。明确网盘个人文件与工作区个人盘的区别；提示工作区 /datasets 和 /models 是只读公共资源。公共上传和毕业论文子入口等后端通过后再显示，不虚构地址或给出已上线承诺。不提供第二套账号或密码、不转发 token、不替换现有个人盘入口，不做整体 UI 重设计。验证成员和管理员、移动端、键盘访问、原有个人盘和工作区跳转，执行现有前端定向测试和生产构建。只交源码和 docs/reports/W4-R45-CLOUD.md，列出 SHA、复跑命令及结果，不部署。

W3 本轮无新动作。W5 等统筹固定合流版本再验收。
