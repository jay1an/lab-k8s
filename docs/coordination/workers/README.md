# 四个 worker 的可复制提示词

**当前请使用 [第二轮提示词](ROUND2.md)。** 第一轮 W1/W2/W3 已交付，用户新增蓝图后采用官方 Coder 成品和独立 Lab 服务。下列第一轮任务保留为历史，尤其 W4 的 Coder 源码网页 overlay 路线不再执行。

每个文件都是一份独立任务提示词，已包含背景、必读文件、开发基线、负责范围与交付条件。将对应文件全文发给 worker 即可，不需要补充此前聊天。

用户最新要求：root、宿主机管理和集群管理写操作留到用户与统筹联合验收。已经启动的 worker 应补读绝对路径 `/home/jay1an/coder/development/docs/coordination/PRIVILEGED-OPERATIONS.md`，原分支不会自动收到主分支更新。

- [W1：平台与存储](W1-platform-storage.md)
- [W2：权限与审批后端](W2-policy-backend.md)
- [W3：Kubernetes 执行与模板](W3-runtime-enforcement.md)
- [W4：Coder 网页](W4-coder-ui.md)

先派 W1/W2/W3。W2/W3 的可信身份与接口经统筹冻结后，再派 W4；冻结前 W4 的页面设计可以先行，但不得将 fixture 当作已联调功能。

所有 worker 使用各自 managed worktree 和功能分支。提示词指向同一个已提交基线 `coordination-baseline-v1`。后续模块成果由统筹在集成分支审查合并，worker 不自行合并彼此分支或发布到现网。
