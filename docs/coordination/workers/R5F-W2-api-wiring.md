# W2 修订提示词：完成生产接线和公开数据边界

先读 `/home/jay1an/coder/development/docs/coordination/workers/ROUND5-FIXES.md` 与统筹 R5 报告，从 **`coordination-round5-review-v1`** 使用 `worker/w2-round5-fixes`。基线已包含 W3 的 `internal/coderaccess/`，不能再以包不存在为由留下 production wiring。范围仍 Policy，排除 W3 包；报告 `docs/reports/W2-R5F.md`，不新开 worker/子代理。

1. **真实接线**：在命令入口构造实际 W1 client、W3 `coderaccess.New(Config)` 并注入 Server；目前 Workspaces 永远 nil，CoderPublicHost 也没有从 env 赋值。用受控公开 AccessURL 与 AppHostname 配置，并记录 env→constructor→Server 全部映射。新功能未配置时明确 503，旧接口保持；严禁生产注入 fake 或借手工测试 Server 当接线已完成。
2. **完整 schema/语义**：`decodeStrict` 的 DisallowUnknownFields 不检查必填。当前缺 generated_at/节点 capacity 仍通过，capacity 自动变 0，负 CPU 也通过。对冻结 schema 所有必填/nullable/长度/枚举/整数非负与 safe range/数组等做可靠验证，输出显式 DTO；时间与 source 状态/数值不能自相矛盾。不能修改冻结 schema 放宽，也不能把缺失字段补成 0 来“满足 schema”。空数组与缺字段/null 区分。
3. **统一 URL 信任配置**：公开主站 `coder.lab.internal` 与合法应用 `*.apps.lab.internal` 是不同 hostname 层级，现校验会拒绝 W3 的正常 JupyterLab 地址；同时又允许未配置 :9443。按 ROUND5-FIXES 的主站 origin（含允许端口）+明确 app wildcard 校验，兼容显式合法端口而非全放开端口/子域，不通过任意上游 URL 派生信任根。与 W3/W4 采用同一非敏感部署配置并交对照测试。修改 shared Server 配置字段后适配统筹域名探针，仍须允许合法应用、拒绝未配置目标。
4. **能力和错误**：六种连接不仅枚举有效，还需验证 status/access_mode/href/command 的对应关系、workspace identity/observed_at；不接受停止状态 ready、none 带链接/命令、空 instruction 等矛盾数据。Cursor 错误与依赖故障区分，保留安全的 model validation 400，不把所有类型错误都变 503。本人接口继续严格 owner；404 不泄露其他用户。
5. **凭据/配置**：W1 client 继续禁止重定向、校验大小与固定 base URL（含尾斜杠规范化）；官方 API 调用也不能携用户或服务 token 跟随重定向。W3 修其新 reader，你检查负责范围内既有 `internal/coder/client.go` 的同类行为并加必要回归，不改变已有身份/CSRF规则。错误不能含 token、内部 URL 或上游正文。

先交修订和接线提交供统筹审查，再按共同 ref 跑 **实际生产构造器**：真实 W1 服务（Kube/遥测可 HTTP 模拟）+真实 W3 reader（Coder HTTP 模拟）+Policy/隔离 PG，通过三条公开路径的成功、无会话、跨用户、依赖故障与格式错误；导出 JSON 并按冻结 schema 检查。给 W4 实际 LiveApi 往返入口，不能只有测试 provider 注入。回归原 Go/PG/helper/HTTP 与 v1.1 行为。

`python3 scripts/review/run-r5-probes.py --section policy` 中含 W2/W3 两组，原 5 个 W2 场景须变正式回归；W3 场景由 W3 修。报告实际命令/退出码、共同精确 ref、配置清单/回滚、未执行项。新 schema 不变，root/集群写/现网迁移及部署仍延后。
