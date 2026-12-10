# R41 实卡试点接线补项

固定产品基线 `6f5808555c77a7c5b9adca994fabf27c87226048`。W5 补交的 `target/w5-r41l/` 含 Policy 与 Runtime 日志和三组原样 HTTP，overlay 指向中央源码。执行时中央 `932b700` 到固定提交的产品目录无差异。统筹从固定提交导出源码复跑 W5 探针，结果一致。叠加 W3 `5d7acc7` 后三组各只发一次 stop，另外在同批混入 owner、workspace、build 各不匹配的一条候选，三条都没有调用核验或 Coder。日志 `target/review-r41l-live-gate.rw9J2MJT/{fixed-replay,scoped-runtime,full-expiry}.log`。HTTP 端点和 Pod 观测的试验环境为隔离环境。

门户按 W5 列出的三份测试复跑，22 项通过。固定版 Policy 和叠加 W3 的 Runtime 已构建为静态 Linux amd64 二进制，位置与日志同目录。

现场预检仍为 R40 Policy 与旧 Runtime，试点部署和 Coder 专用写凭据未交付。W3 的 Runtime 在处理时按三项交集过滤，但仍会向共享 Policy 请求整批候选。通过独立试点 Policy 数据库，或给试点凭据的候选及核验入口绑定测试 owner，可补齐读取边界。四张 T4 在预检时均空闲。

## 直接发给 W2

沿用 `worker/w2-round6-auth-evidence`，参考 `1d182e1`。以固定版为基线，先给 W3 试点 Policy 服务地址、专用 runtime 凭据引用和范围契约，在隔离 PostgreSQL 真正配置一个测试账号基础 1 张、无旧授权，验证正常申请并审批额外 1 张。交可渲染配置及实际读回证据，证明试点接口只能读、核验该测试账号的数据。若采用独立数据库，只登记试点账号，并说明试点工作区如何取得这一账本的准入。修正账本查询，`reservations.id` 即预留 ID，`$1` 绑定 owner，并给出 `grant_id`。A、B 都占用时应为 `remaining_cards=0`。用隔离数据库实际跑通查询并记录到期前后的预留状态。使用本地合成值提交产物，真实 UUID 和凭据由现场统筹注入。

## 直接发给 W3

沿用 `worker/w3-round6-joint`，以固定基线及 `5d7acc7` 准备可渲染的试点部署。试点 Runtime 使用专用 Coder 写凭据，实际配置必须同时固定 owner、workspace 和当前 start build，Pod 观测权限仅限测试命名空间。把缺任一范围的配置在渲染时拒绝，交真实使用的 workload 参数、Secret 引用、RBAC 及撤销步骤。可先与 W2 并行做渲染和本地 HTTP 验证，随后对接 W2 的试点 Policy 与 runtime 凭据引用。验证候选读取和核验均限测试账号，混入范围外候选时没有 Coder GET/POST。用隔离 Coder 验证写凭据能停止测试账号工作区，尝试操作第二个账号时被拒。避免重复运行共享控制器。现场部署由统筹执行。

## 现场顺序

W2 与 W3 可并行准备。收到两份可渲染材料后先联合核对版本、账户范围和凭据边界，试点实例就绪后按 [实卡验收表](ROUND41L-REAL-GPU-ACCEPTANCE.md)串行验证三组场景。W5 此时核对真实 Coder 停止构建、Pod UID 和 GPU UUID 的归还顺序。
