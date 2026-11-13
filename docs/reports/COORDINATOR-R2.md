# 第二轮统筹验收

结论：W1/W2/W3 第二轮交付已完整读取，并导入 `integration/review-round2`；原分支与现网保持不变。已有测试通过，但增补验收暴露了权限、真实模板和接口接线问题，不能部署。下一轮固定唯一接口，不再允许各模块自行退回 v1.0。

## 收到的版本

| Worker | 分支 | HEAD |
| --- | --- | --- |
| W1 | worker/w1-round2 | `2e967f7` |
| W2 | worker/w2-round2 | `f7a71e3` |
| W3 | worker/w3-round2 | `54c0ad6` |

原报告在 `W1-R2.md`、`W2-R2.md`、`W3-R2.md`。W3 实际对接的是旧 W2 v1.0；其报告中的 Namespace 冲突是旧实现现象，W2 的真正 R2 已使用完整 UUID，但 W3 并未消费它。

## 实际复验

- W1：32 项执行器测试与 55 项存储测试通过。首次受继承的 http_proxy 影响，localhost 请求返回 502；仅在测试进程移除代理后全部通过，未修改全局代理。
- W2：在用户态 loopback PostgreSQL、各测试进程独立 schema 中复跑 `go test -count=1 ./...`、`go vet ./...` 通过。
- W3：其自身 `go test -count=1 ./...`、`go vet ./...` 通过。
- 使用已缓存的 Linux Terraform 和 coder provider 2.20.0，在统筹 target 下离线导出 schema：`coder_workspace` 有 `template_id`、`template_version`、`transition`，**没有** `template_version_id`。
- 构建并实际调用 helper，返回 `{"allow":true,"reservation_id":"...","spec_revision":1}`，含 bool/int，不满足 external data source 的字符串结果契约，也与模块比较字符串 `"true"` 不一致。
- 对 W2 增补真实 HTTP/PostgreSQL 验收探针，复现下列四个失败。临时测试只写在统筹评审目录的模块内，执行后删除。可复现源码保存在 `scripts/review/policy-r2-regressions_test.go.txt`，运行日志在忽略的 `target/review-round2/policy-probes.txt`。
- “精确等于额度”的探针表面通过，但它没有先注册绑定，且 Allow=true 会掩盖拒绝 code；该结果不证明没有重复扣账。正式回归需通过完整 binding 链路后断言占用与约束，说明见 `scripts/review/README.md`。
- 没有执行 root、现网数据库恢复、NFS/配额写、Kubernetes 写、server dry-run 或网页发布。

## 增补验收失败

### R2-01：官方登录 Cookie 不识别

官方固定 Coder SDK 的 Cookie 名为 `coder_session_token`。Lab API 读取 `CoderSessionToken`，只有自定义 header 的测试通过；实际浏览器带官方 Cookie 请求 `/me` 得到 401。

修正 Cookie 时必须同时补 Cookie 写接口的 CSRF/Origin 防护，不把登录修复变成新越权路径。

### R2-02：缺少绑定或超额仍被允许

`Decide` 对未知 workspace 没有可信 binding 时继续允许。它先设置 `Allow=true`，随后超额分支只写拒绝 code 而未清除 Allow；HTTP 层又仅在 Allow=false 时输出 code。

实际探针：普通用户 Namespace 中全新随机 Workspace 被返回 allow=true；请求 1,000,000 millicores（超过 8,000 上限）仍返回 allow=true 和空约束。必须作为发布阻断项修复，不能把此响应接给 W3。

### R2-03：绑定重试仍触发旧主键冲突

迁移新增 `(workspace_id,spec_revision)` 唯一索引，但保留了旧 `workspace_id` 单列主键；`RegisterBindingRevision` 重放同一绑定或写第二版时，会触发 `workspace_bindings_pkey` 23505。

原名为“两工作区与规格更新”的测试只调用 admit，没有把 binding 的完整更新链路走完。需要正式幂等与合法版本更新回归。

### R2-04：模板 helper 没走过真实接口契约

模块引用 provider 不存在的 `template_version_id`，程序打印 bool/int，未明确依赖工作负载的 gate，Stop/Delete 也没有程序内绕过。报告描述了后置 binding，但程序实际只调用 admit；旧 binding 与实际创建次序仍需修复。

`admit` 必须在允许创建前持久化可信预留/绑定。实际 Pod 观察再兑现占用，不能因后置 binding 尚不存在而放宽准入，也不能让运行 Pod 的预留在 600 秒后无条件退款。

## 跨模块问题

- W1 调 `/storage/tasks/lease`、`.../result`，期望 `tasks[]`、`display_username`、嵌套 binding；W2 实现 `/claim`、`.../report`，返回单 `task`、平铺结果。即使 URL 改对，正文仍不兼容。
- W3 R2 仍用旧 HMAC、单用户 snapshot/binding 与用户 ConfigMap；新 W2 只接受角色 Bearer、批量 desired-state 与 decide。原集成脚本没有验证新服务，且 `go test | tail` 会掩盖测试退出码。
- W2 公共 OpenAPI 的 Home/Grant 等 DTO 是嵌套视图，HTTP 仍返回平铺数据库结构；文档头、Cookie、鉴权和 server URL 也残留旧 bridge/HMAC 内容。不能直接让网页生成器使用旧文件。
- W2 的 desired-state 仍用基础 budget，未完整纳入 Grant；把 ScratchBytes 填进 ephemeral-storage，导致 Scratch=0 时可能把模板必需的 128Mi 系统临时存储也限为 0。
- W3 observer 只选择带 managed-by 的 Pod，但主模板 Pod 没有该标签；观察与释放仍依赖进程内 seen 集合，重启/网络故障后不可靠。新 W2 则仅存观测，不会将 RESERVED 兑现为 COMMITTED。
- 候选 Coder Namespace 已变为 `lab-coder-official`，W2 desired-state、W3 ServiceAccount/网络和部署配置还需要统一参数化。W2 Deployment 清单依然是旧单监听环境变量，不能直接部署。
- 两台 T4 同时承载 CPU-only；如果打 GPU NoSchedule taint 却不允许 CPU-only 容忍，两台都会无法调度 CPU。首期不新增此 GPU taint，继续以受保护池/型号约束和准入授权执行。

## 本轮确定的下一步

1. 公开网页契约冻结到 `contracts/portal-public.v1.1.openapi.yaml`，18 个子路径，仅公开接口；Cookie、CSRF、nullable 与独立网关说明纠正。五套 `/me` fixture 在 `contracts/portal-public/v1.1/examples/`，明确只用于界面开发。
2. 内部接线以 W2 v1.1 的角色 Bearer、`claim/report`、批量 desired-state、只读 decide 为唯一方向；语义补充见 `contracts/FREEZE-v1.1.md`。
3. W1 仅补存储 runner 接线；W2 修复真实认证/权限/绑定/生命周期及公开 DTO；W3 改接真实 v1.1 并完成可恢复观察。每方从包含三者真实 R2 的同一标签开始，不再猜对方未提交代码。
4. W4 可以同步开始独立 Portal 的组件与明确标注的 fixture 模式；真实接口联调与上线仍需后端修订通过，不能把原型当产品验收。

“接口冻结”表示开发目标和字段确定，**不表示现有实现通过、安全可部署或已完成现场验证**。
