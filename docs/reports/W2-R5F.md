# W2 R5 修订报告：真实接线与公开数据边界

分支 `worker/w2-round5-fixes`，工作目录 `/home/jay1an/coder/worktrees/w2-round5-fixes`，
基线 `coordination-round5-review-v1`（`087bf3a`）。未执行 root、集群写、现网迁移或部署。

## 1. 提交

| commit | 内容 |
| --- | --- |
| `6488064` | 生产接线、严格 schema、统一 URL 白名单、连接语义、凭据重定向 |
| 本报告提交 | 真实构造器联调脚本、探针适配、报告 |

## 2. 真实接线（env → constructor → Server）

| 环境变量 | 构造 | Server 字段 |
| --- | --- | --- |
| `LAB_POLICY_RESOURCES_URL` + `LAB_POLICY_RESOURCES_TOKEN` | `resources.New(url, token)` | `Resources` |
| `LAB_POLICY_CODER_URL` + `LAB_POLICY_CODER_TOKEN` | `coder.New`（既有） | `Coder` |
| `LAB_POLICY_CODER_ACCESS_URL` + `LAB_POLICY_CODER_APP_HOSTNAME` + 上面两者 | `coderaccess.New(Config{APIBaseURL, AccessURL, AppHostname, Token})` | `Workspaces`、`CoderAccessURL`、`CoderAppHostname` |

- `Workspaces` 不再恒为 nil：只有三项都配置时才构造，否则新接口显式 503。
- `CoderPublicHost` 已删除，改为 `CoderAccessURL *url.URL` + `CoderAppHostname`。
- 生产无 fake 分支；测试 provider 只在 `_test.go` 中注入。

## 3. schema 与数值

在 raw JSON 上先做**必填检查**（`checkSnapshotPresence` / `checkWorkspaceListPresence` /
`checkConnectionsPresence`），再 `DisallowUnknownFields` 解码：

- 顶层 `generated_at/sources/summary/nodes`、`summary` 全部 10 个键、每个 node 的 15 个键、
  每个 GPU 设备的 8 个键、四类 source 各自的 4 个键都必须存在。
- `capacity`/`allocatable` 在 node 与 summary 改为指针：缺失是 `nil`，空对象才是 0；
  `checkSnapshotPresence` 同时要求键存在。
- 整数必须 `0 ≤ v ≤ 9007199254740991`；利用率 0–100；枚举与数组上限按 schema。
- Source 语义：`fresh` 必须有 `observed_at` 与 `fresh_until`，`stale` 必须有 `observed_at`，
  `fresh_until ≥ observed_at`；`unavailable/unknown` 允许 null。
- 空数组与 null 分开：`gpu_devices: []` 是已确认无卡，缺失字段被拒绝。

## 4. URL 信任（与 W3/W4 同一配置）

- 主站：`LAB_POLICY_CODER_ACCESS_URL`，例如 `https://coder.lab.internal`；
  校验同时匹配 host 与**显式端口**。未配置端口时 `:9443` 被拒绝。
- 应用：`LAB_POLICY_CODER_APP_HOSTNAME`，例如 `*.apps.lab.internal`；
  只接受该 wildcard 下的子域，端口仅空或 443。
- 主站与 app 是两个独立信任根，不从响应 URL 推导。`javascript:`/`data:`/`file:`/userinfo/
  外部域全部拒绝。
- `workspace.coder_url` 只走主站校验；连接 href 允许主站或 app wildcard。

## 5. 连接语义

`status/access_mode/href/command` 矩阵已强制：

| status | access_mode | 要求 |
| --- | --- | --- |
| ready | direct | href 必填、command 为空 |
| ready | instruction | command 非空、href 为空 |
| handoff | coder_handoff | href 必填 |
| stopped/starting/not_configured/unavailable | none | href/command 为空、reason_code 必填 |

另外：workspace 状态为 `stopped/deleted/deleting/failed` 时，任何连接不得为 `ready`/`handoff`；
workspace_id 必须与路径一致；`observed_at` 必须为 RFC3339。

## 6. 凭据与错误

- W1 client 与 Coder client 都 `CheckRedirect → ErrUseLastResponse`，凭据不跨主机。
- 错误统一 `Error` envelope：401 未登录、403 账号、404 非本人/不存在、400 输入、503 依赖。
  响应不含 token、内部 URL 或上游正文。
- cursor 过长/控制字符是 400，不是 503；上游畸形数据才是 503。

## 7. 验证证据

### 7.1 单元/HTTP/回归

```sh
go build ./... && go vet ./...                 # 通过
LAB_POLICY_TEST_DSN=... go test -count=1 ./... # 全部通过（含原有 78 项 + 新增）
```

### 7.2 统筹探针

```sh
LAB_POLICY_TEST_DSN=... python3 scripts/review/run-r5-probes.py --section policy
```

W2 五个场景全部 PASS：
`RequiredResourceField`、`MissingCapacityDoesNotBecomeZero`、`NegativeResourceAmounts`、
`SiblingAppDomainCompatibility`、`UnconfiguredPublicPort`。
同 section 的 5 个 W3 `coderaccess` 场景仍 FAIL（`Redirect...`、`DisabledHealthcheck...`、
`UnknownHealth...`、`UseOfficialSubdomainName`、`MalformedList...`），属 W3 范围。
为适配新字段，`scripts/review/policy-r5-regressions_test.go.txt` 的两处 `Server` 构造改为
`CoderAccessURL` + `CoderAppHostname`，断言未削弱。

### 7.3 真实生产构造器联调（本机跨服务）

```sh
PG_BIN=... PG_LIB=... LAB_POLICY_TEST_DSN=postgres://.../postgres \
python3 services/lab-policy/scripts/r5-live.py
# exit 0
```

脚本用**真实 `lab-policy` 二进制**（不是测试注入），通过环境变量构造
`resources.New` 与 `coderaccess.New`，连接：

- 真实隔离 PostgreSQL（随机数据库，结束即删）；
- W1 资源服务：HTTP 模拟，返回冻结样例 `resources-mixed-synthetic.json`；
- Coder：HTTP 模拟（`/api/v2/users/me`、`/api/v2/workspaces`、`/api/v2/workspaces/{id}`）。

结果：

```
resources status: 200
workspaces status: 200
connections status: 200
live: all three public routes 200 and schema-valid; anonymous 401, unknown 404, outage 503
```

导出的 `resources.json`、`workspaces.json`、`connections.json` 用 `jsonschema` Draft 2020-12
对冻结 v1.2 校验通过，位于忽略的 `services/lab-policy/target/r5-live/`。
**模拟边界**：Kubernetes 与 Coder 是 HTTP 模拟，不是真实集群；未验证真实 NAS/Coder 会话/IDE。

## 8. 给 W4 的入口

- Base：`http(s)://<policy>/api/v2/lab/platform`
- 会话：官方 cookie `coder_session_token` 或 `Coder-Session-Token` 头
- 三条路径：`/resources/snapshot`、`/workspaces?limit=20&cursor=`、`/workspaces/{id}/connections`
- 响应 `Cache-Control: private, no-store`；未配置依赖时 503，页面应显示中文“暂不可用”。

## 9. 配置清单与回滚

| 变量 | 必需 | 说明 |
| --- | --- | --- |
| `LAB_POLICY_RESOURCES_URL` | 资源接口 | W1 内部地址，不含 userinfo |
| `LAB_POLICY_RESOURCES_TOKEN` | 资源接口 | Secret，只读 Bearer |
| `LAB_POLICY_CODER_ACCESS_URL` | 工作区/连接 | 公开主站 origin（含端口） |
| `LAB_POLICY_CODER_APP_HOSTNAME` | 连接应用 | 独立 wildcard，如 `*.apps.lab.internal` |

回滚：删除 `LAB_POLICY_CODER_ACCESS_URL`/`APP_HOSTNAME` 后工作区与连接接口回到 503，
资源接口可独立保留；再删除 `RESOURCES_*` 则资源接口也回到 503。旧 v1.1 接口始终不受影响。

## 10. 未执行

1. 真实 W1 `lab-resources` 服务与真实 Coder 实例未接入（本轮为 HTTP 模拟）。
2. 真实集群新鲜度、逐卡遥测、桌面 VS Code 交接步骤仍需现场验收。
3. 部署清单已更新变量名，但未 apply。
