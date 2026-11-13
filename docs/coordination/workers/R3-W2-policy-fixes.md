# W2 第三轮：关闭实际权限失败，完成可用的 v1.1 生产者

你负责独立 Lab API。统筹已复跑 R2 Go/PostgreSQL 检查通过，但增加的真实 HTTP 探针复现了发布阻断问题。请修复并给可单独集成提交，不重新设计架构、不拆代理。

## 起点与资料

仓库 `/home/jay1an/coder/development`，从 `coordination-round3-v1` 建独立 `worker/w2-round3`，保留旧工作。必读 `AGENTS.md`、`contracts/FREEZE-v1.1.md`、`contracts/portal-public.v1.1.openapi.yaml`、`docs/reports/COORDINATOR-R2.md`、`scripts/review/policy-r2-regressions_test.go.txt` 和 root 执行约定。

范围：`services/lab-policy/`、`coder-templates/helpers/lab-policy/`、你负责的内部 v1.1 schema/样例，报告 `docs/reports/W2-R3.md`。公开冻结文件由统筹维护，需要变更说明具体字段，不能另起一版绕开。

## 优先修复并单独交付

1. 官方 Cookie 名为 **coder_session_token**，不是 CoderSessionToken。修复真实 Cookie 登录，补 Cookie/header 冲突与无效会话拒绝；实现冻结契约的 `GET /me` Lab CSRF token、Cookie 写操作 X-Lab-CSRF 与配置同源 Origin 验证。不能仅改 Cookie 名而没有 CSRF。Header-only CLI 保持独立安全路径。
2. `Decide` 缺失可信 Workspace binding 时必须拒绝；核对绑定 owner/Namespace/build/规格和有效预留，不以 Namespace 额度兜底放行。超额分支必须返回 Allow=false，禁止产生 allow=true + 空约束。统筹已实际复现 1,000,000m 请求被允许。
3. 绑定版本迁移要移除旧 workspace_id 单列主键，建立真正适用的复合键/唯一约束；同一 build/spec 重试幂等，不追加无穷 revision；合法新 build 规格更新可成功。补真正经 binding API 的两 Workspace/Update 测试，不能只测 admit。
4. 公共 DTO 严格匹配 `portal-public.v1.1.openapi.yaml`：Home.quota/backend/last_error、Grant.spec/state、Request.decision 等由公开视图序列化，不能直接暴露数据库平铺 model。修复 null 语义，补每个公共端点 schema 一致性回归，`/meta` 版本正确。五个 `/me` 样例供 W4 开发，不是实际运行数据。

这些修复先提交给统筹；其他 worker 和 W4 不必等整套生命周期代码完成才得到正确接线版本。

## 闭合真实创建与生命周期

- helper 必须在成功返回前持久化有效预留和可信绑定，创建后补 binding 不能作为唯一方案；失败仍 fail closed。无绑定不得因“首次创建窗口”放行。
- 验证真正的固定 provider 2.20.0：没有 `coder_workspace.template_version_id`，应从官方 build API 得到真实版本。helper 外部数据结果必须全部为字符串，且响应 allow=false 必须非零退出。pin external provider 依赖，不能用默认 latest。
- 真正接进受控模板 DAG，确保所有受管工作负载先依赖 gate。Stop/Delete 依据官方注入的 transition 安全跳过新增授权，不因为 Lab API 不可用阻断释放。不要把 provisioner token 定义成用户可见模板变量或写到 TF 状态/Workspace。
- 资源观察需要兑现 RESERVED→COMMITTED，Running/Pending 的真实资源不能因 600 秒 sweeper 免费退账。停止确认后释放，可从持久状态恢复；不同 build/对象 UID 的旧回报不能释放新实例。用用户态 fake Kube + 真数据库验证，不需要 root。
- 只读准入不重复计当前 Workspace 的已授权预留；Grant 对当前绑定的有效性与新申请次数分开。补 Basic 获批 GPU、授权用尽后当前已批准实例、到期重启、并发与撤销测试。
- desired-state 与共享样例结构一致，提供 W3 需要的 HomeReady/claim/identity、工作区/build/reservation、revision；有效额度包括当前 Grant，Home 未 Ready 时零计算安全引导。系统 ephemeral-storage 与 Scratch 分开，Scratch=0 不能把模板必需的 128Mi 也限成 0。
- 存储任务使用统一 claim/report。补 username、NamespaceReady 前领取控制、任务当前 owner/quota/UID/claim/导出证据验证、attempt/lease fencing、冲突回报拒绝、幂等结果。不能 READY 只校验“一个正数 + enforce 字符串”。
- 同步 Deployment/Service/NetworkPolicy 为真实双监听、角色令牌、Coder URL/token 和 CSRF 配置；停止旧 LAB_POLICY_LISTEN/BRIDGE_SECRET。候选 lab-coder-official 与旧 Namespace 不混用，地址/SA/端口由配置提供。
- 清理内部 OpenAPI 顶部仍写进程内 bridge/HMAC、错误服务器前缀、旧 Cookie 等残留；实现、规范和共享样例不能各一套。

## 证明与交付

把统筹失败探针变成正式测试。注意 `scripts/review/README.md` 中精确额度探针的局限：正式测试先建立可信 binding，再核验约束和账本，不能复制旧的表面成功条件。补 template helper 的真实进程输入/输出、固定 provider validate、HTTP 与 DTO、两服务实际契约、重启/故障状态。可以使用现有官方 Linux Coder 产物 + 用户态 PostgreSQL/回环端口做认证和 API 验证；不要把无需 root 的这些验证全部留到现场。

不运行 root、系统安装、集群写或现网数据库迁移。交付 `W2-R3.md`、提交、接口一致性证据、实际测试与未执行项。上面“优先修复”的代码可先交，以便 W1/W3 和 W4真实联调。
