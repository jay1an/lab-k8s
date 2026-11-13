# W1 第三轮：只做存储任务接线与契约回归

你负责 Lab Storage。统筹已复跑你的 32+55 测试通过，并保留官方 Coder 候选、NFS/配额与 PV 幂等修复。这轮不要重做它们，集中完成与真实 Lab API 的接线，不拆代理。

## 起点和范围

从仓库 `/home/jay1an/coder/development` 的 `coordination-round3-v1` 建独立分支 `worker/w1-round3`；可复用原 worktree，确认干净后切新分支，不覆盖已有工作。该 ref 已含三方真实 R2。

先读 `AGENTS.md`、`contracts/FREEZE-v1.1.md`、`docs/reports/COORDINATOR-R2.md`、`docs/coordination/PRIVILEGED-OPERATIONS.md`。仅改 `services/lab-storage/`、对应 `deploy/storage/` 和相关测试，报告 `docs/reports/W1-R3.md`。中央契约修改先向统筹报告。

## 必须完成

1. runner 改为角色 Bearer 调 **内部监听**的 `/internal/v1/storage/tasks/claim`，请求 `{worker_id,wait_seconds}`；响应是单个 `{task:...}` 或 `{task:null}`，不是 tasks 数组。配置 endpoint 不得带旧 `/api/v2/lab/platform` 前缀。
2. 使用任务中的 `username`，不再猜 `display_username`。校验 UUID、Namespace、批准 quota_bytes 与任务身份。Namespace 未 Ready 时不要提前耗尽失败重试。
3. 将本机执行结果规范化为 `/internal/v1/storage/tasks/{id}/report` 的平铺 DTO：status、claim、volume、UID/GID/project、hard_limit_bytes、enforce，以及 Namespace/Home/导出验证证据。不能只改 URL 而仍发送嵌套 binding。
4. 和 W2 的租约 fencing 对齐，持久保留领取 attempt/lease 信息；陈旧结果不得覆盖新开通。outbox 原子写、正确权限、可恢复、幂等；已成功但回报失败不能重复分配身份/卷。只在自己的注册表/任务目录内操作。
5. localhost 测试不能被继承的 http_proxy 绕到外部代理；固定内部端点的代理策略要明确，测试不修改全局环境。
6. 用**真实 W2 服务 + 用户态 PostgreSQL + 你的真实 Runner** 做领取、调用执行器（主机/配额/Kube 可以用明确 fake）、回报、重复投递、失败重试、空队列、失效租约的流程验证。不得只写一个接受你自定义 schema 的 HTTP mock 后宣称跨模块通过。W2 尚有问题时先交适配代码，统筹给出修订 ref 后补最终往返，不回退旧接口。
7. 保留 Scratch 禁用状态，不因网页要演示而开放尚无供给器的功能。保留现网与全部旧数据；部署/安装/NFS 与 root 步骤仍待联合验收。

交付新增提交、`W1-R3.md`、对接的 W2 精确 ref/契约版本、真实测试与未执行项。所有 root、系统安装、集群写依然禁止提前执行。
