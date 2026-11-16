# W3 R8P：实际产物消费、同源路由与保保护回滚

状态（2026-11-16）：**准备完成；未 apply、未导入镜像、未改 DNS/TLS/网关。**
最终合流仍需 W1/W2 本轮 R8P 实物提交后重跑并记录具体 ref；本报告不把旧 R8 producer 当本轮输入。

| 项目 | 值 |
| --- | --- |
| 分支/工作树 | `worker/w3-round6-joint` / `/home/jay1an/coder/worktrees/w3-round6-joint` |
| 中央基线 | `coordination-round8-pack-review-v1`（产品 `c4ae6f5`） |
| 消费路径 | W1 `deploy/platform/new-pilot/postgres-candidate.yaml`；W2 `services/lab-policy/deploy/lab-policy.yaml`、`deploy/candidate-config/identity/keycloak.yaml`；W4 `deploy/lab-portal-candidate/k8s`；W1 `deploy/candidate-artifacts/runtime-pvc.yaml` |
| 报告 | 本文件 |

## 1. 平台渲染器：按组件校验 + 真实来源

`deploy/coder-candidate/platform/sources.yaml` 已改为真实 producer 路径，并新增 `runtime-pvc` 组件。
`render-platform.sh` 现在：

- **按组件**校验声明的 kinds、namespace 和可选名称；不再用累计集合判断（`skipped` 会报错）；
- 每个 `containers`/`initContainers` 的 image 都必须是 `@sha256:<64hex>` 且不含 `REPLACE/:latest` 等占位，
  Runtime 的 tag 镜像同样阻断；
- 全局检查重复对象、ServiceAccount/PVC 引用、阶段 A 的 Namespace→Secret→Deployment 顺序；
- 失败时**先删除本次 `stage-<X>.yaml`** 再写 `PLAN.json`，旧绿包不会残留；
- `--review-layout` 只写 `stage-<X>.plan.yaml`，永不产出可部署同名文件，`deployable=false`。

实测（真实 producer 路径 + 临时 token/TLS）：

```text
stage A 实际产物          exit 1，13 blockers，无 stage-A.yaml
  - policy/idp 镜像仍是 REPLACE 占位
  - database Service 名为 candidate-postgres（期望 postgres，待 W1 R8P）
  - runtime-pvc 仍是 runtime-pack（期望 lab-platform-runtime，待 W1 R8P）
  - 缺 W2 的 lab-runtime-policy-token Secret
missing-kind 组件          exit 1，无 apply 文件
--review-layout           仅 stage-A.plan.yaml（30 objects，deployable=false）
旧 stage-A.yaml 预置       被删除，不残留
```

## 2. Coder 最终接线

- ConfigMap 增加 `CODER_OIDC_ISSUER_URL=https://idp-candidate.lab.internal/realms/lab-candidate`、
  `CODER_OIDC_CLIENT_ID=coder`、`CODER_DISABLE_PASSWORD_AUTH=true`、`CODER_DISABLE_SIGNUP=true`；
- Deployment 从 `coder-secrets` 注入 `oidc-client-secret`（Secret 引用，不写值）；
- DB 网络选择器改为 `lab-candidate-r8` / `postgres`（W1 R8P 改名后匹配），
  并新增到 `lab-idp-candidate:8080` 的 OIDC egress，未放开全通配；
- 渲染实测：Deployment 含 OIDC issuer、禁用密码开关、新 DB/IdP 选择器。

W2 的 OIDC-only patch 尚未以文件形式合流；W3 已在自身清单内实现等价配置，最终以 W2 提交为准复核。

## 3. 准入 TLS：同一条渲染链

- `render-pilot.sh` 新增 `--tls-dir`：读取 `ca.crt/tls.crt`，校验 SAN 必须覆盖
  `lab-runtime.lab-runtime-system.svc`，把 CA 注入 3 个 webhook 的 `caBundle`；
- 未提供 `--tls-dir` 时在输出目录生成同一次 serving 证书（与 `certs/secret.sh` 同一份），
  因此 Secret 与 webhook 信任根必然一致；
- SAN 不匹配或证书缺失 → exit 1，不产出可执行包；
- `pilot_bundle_lib.py` 增加校验：3 个 `caBundle` 非空且完全相同。

实测：3 个 webhook `empty-ca=0`、`same-ca=True`；错误 SAN 的 tls-dir → exit 1。

## 4. 同源路由与 IdP 白名单

唯一公开 origin `https://coder-candidate.lab.internal`，实际文件
`deploy/coder-candidate/network/caddy-routes.caddyfile`：

| 路径 | 上游 |
| --- | --- |
| `/lab/`、`/lab/signed-out` | Portal 30081 |
| 精确前缀 `/api/v2/lab/platform` | Policy 30082 |
| 其余（含终端路径） | Coder 30080 |
| `*.apps.coder-candidate.lab.internal` | Coder 30080（保 WebSocket/Cookie） |
| IdP：候选 realm 的 discovery、`protocol/*`、`login-actions/*`、`/resources/*` | Keycloak 30083 |

用现有用户态 Caddy + 临时回环上游实测：

```text
idp /realms/lab-candidate/protocol/openid-connect/auth   200  PASS
idp /realms/lab-candidate/.well-known/openid-configuration 200 PASS（修复前 403）
idp /admin/master/console                                403  PASS
idp /realms/master/protocol/openid-connect/auth          403  PASS
同源三分流（三个独立上游）：/lab/→portal、/api/v2/lab/platform/me→policy、
  /、/api/v2/workspaces、/@alice/ws/terminal→coder 全部 PASS
```

中央探针只把 `30080/30083` 替换为回环上游，因此其 `/lab/`、`/api` 两行在真实分流下必然 502；
我用三个独立上游证明了正确分流。建议统筹把 30081/30082 一并替换后再跑该两行（属探针适配，不削弱判据）。

NodePort 直连绕过：Caddy 白名单不保护直连 30083；文档要求同时确认 Keycloak 管理端口不发布、
节点防火墙仅允许 host 网关访问 30083，并给出 `curl` 拒绝验证。

## 5. 回滚：保留 Runtime 观察者

Runtime 是 `--mode=all`（webhook 后端 + 释放观察），默认回滚**不先停它**。新顺序：
记录账本 → 冻结 Coder（内置 provisioner）与外部 provisioner → 等 Pod 真正删除 →
检查 `rs,sts,ds,job` 创建者 → 按 owner 停工作负载 → 等 `released=true` → 最后停观察者/服务。
完全拆准入另列五项前置证明，且明确“Events 无重试”不足以证明无在途请求。
`check-rollback-order.sh` 强制该顺序；删掉 released 等待即 exit 1。

## 6. 阶段文件映射与执行顺序

| 阶段 | 输入/生成 | 输出 |
| --- | --- | --- |
| 0 | `certs/gen.sh`、`certs/secret.sh` | `tls-secret.yaml`（先于 Deployment） |
| A | W1 PG/卷、W2 Policy/IdP、W4 Portal、W1 runtime PVC、W3 Runtime base/Coder | `stage-A.yaml` + `PLAN.json` |
| B | 两名测试身份（OIDC 登录） | 两个真实 Coder UUID（不要求等于 IdP sub） |
| C | `--stage C --owner-uuid …` + W1 Home 输入 | `stage-C.yaml`（admission，同 serving CA） |
| D | 受控模板发布 | CPU 工作区创建/拒绝/停止 |
| E | 许可 Grant | 单卡 GPU 与重复超额拒绝 |

## 7. 未执行与阻塞

未执行：apply/server dry-run、镜像导入、数据库创建/恢复、NFS/配额、DNS/TLS/Caddy 写、
真实账号/工作区、终端与 IDE 实连。

阻塞：W1 R8P 把 Service 改为 `postgres`、PVC 改为 `lab-platform-runtime` 并给出镜像 digest；
W2 R8P 的 Policy/IdP 镜像 digest、`lab-runtime-policy-token`、OIDC-only patch 文件与模板 UUID；
W4 最终 k8s 清单已可作为来源（路径存在）；operator 的证书/DNS/Caddy。

最终 bundle 必须在本轮共同 ref 上重渲染并复核 W1/W2/W4 文件 hash；本报告不声称平台已就绪。
