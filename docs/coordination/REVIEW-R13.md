# R13：Home 卡住、状态联动与模板复用

2026-11-17，新加坡时间。用户确认异常是**配置 Home 后一直停在配置中**，并要求提交/审批/存储完成后自动更新，以及复用旧模板和缓存。

## 本次实际诊断

- 五应用和两采集 Pod 全部 Ready、零重启；11个相关读取接口均200，管理员列表/两个详情/审批/门户工作区/Coder工作区均无JS异常。未复现服务崩溃；退出后的401是本次探测的预期结果。
- 用户已把两账号额度改为24vCPU、64GiB、3工作区、100GiB Home；成员标准GPU1、管理员2。管理员tier=gpu，Lab管理员角色仍独立。**保留这些用户编辑，不重放旧零额度seed。**
- 成员 Home NOT_CONFIGURED；管理员 Home PROVISIONING，容量100GiB、enforce=unknown，任务 `6dbd3680-6331-4ffb-acd8-423f10ebd1ea`。没有实际存储执行器/任务桥接在运行；现有NFS CSI Pod不等于Home执行器。没有完成真实Home目录/配额/PVC创建。
- 申请/授权/工作区列表均为空，官方Coder页面明确无可用模板；新候选没有安装Runtime准入。审批授权页面存在，不代表创建Pod链已启用。
- 四卡型号/显存/利用率fresh，节点整卡申请数0；collector确实固定逐卡allocation=unknown，尚无GPU UUID→Pod/用户分配映射。permission_label映射未配置；硬件采集通过不能算逐卡分配归属通过。
- 保存额度、审批与Home提交已有一次局部reload，但全局me/跨页缓存不统一失效；Home无完成轮询。成员预算Home100GiB但Home未创建，界面仍提示“尚未配置容量”，文案混淆额度与存储实际状态。

## 可复用实物

- `/home/jay1an/coder/snapshot-2026-11-13/templates/` 保留10份source.tar，包括lab-jupyterlab、lab-vscode-web-pilot、pilot-gpu等。
- 当前 `deploy/coder-pilot/workspace/main.tf` 已包含官方Agent、code-server/JupyterLab、可信Home及Policy admission gate，可作当前受控模板基础；不直接恢复旧personal_homes绑定。
- 旧目录还保留version.json/variables.json。已从lab-jupyterlab、lab-vscode-web-pilot、pilot-gpu三份variables取出精确workspace_image，全部与两节点cache吻合。
- 两计算节点都报告CPU、VS Code Web、JupyterLab镜像及CUDA base缓存。精确缓存引用见[脱敏快照](fixtures/r13-observed-state.json)，不把tag存在当任意新镜像存在。
- `/data/lab-candidate-r8/runtime-pack` 有Terraform、helper和三个Linux amd64 provider，版本coder2.20.0、kubernetes2.38.0、external2.3.4。
- 旧锁文件的coder/external包记录不适配本地Linux缓存；统筹仅在QA副本用 `providers lock -fs-mirror=... -platform=linux_amd64` 补齐平台记录后，**离线init与validate都exit0**。没有联网重新下载，未改产品锁文件。材料 `target/review-r13/template-offline/`；W3采用正确Linux锁记录。

脱敏样例可给worker；原 `target/review-r13/admin-diagnostic.json` 含会话CSRF，**不交worker**。不读取或改动真实用户数据，不对当前队列做新的申请/批准/取消/删除。

## 接下来仅原W1/W3/W4

1. [W4状态联动](workers/R13-W4-refresh.md)：先修自动刷新与真实状态提示。
2. [W1存储执行](workers/R13-W1-home.md)：接通现有Home任务，准备有根权限边界的联合操作。
3. [W3模板和CPU试点](workers/R13-W3-reuse.md)：复用缓存，准备namespace/准入/受控模板的CPU最小接线。

W2暂不重派，不新worker。可以并行开发，实际执行顺序是Namespace/准入基础 → Home硬配额与Retain卷验证 → 模板登记并向成员发布 → 小CPU工作区 → 终端/IDE；GPU工作区与逐卡归属后续接。Home/磁盘/准入/真实模板发布等新现场写，须先交具体清单与回退，再由用户/统筹联合执行。当前尚未授权worker做任何现场写。
