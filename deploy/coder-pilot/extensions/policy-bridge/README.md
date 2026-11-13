# Coder 策略桥（policy-bridge）

**停用：不可部署。** 本目录为第一轮源码 overlay 交付，统筹已发现公共/内部调用的权限隔离问题，且用户已改用官方 Coder + 独立 Lab API/模板路线。不得将本 overlay 接入新构建；保留供审查和历史对照。详见 `docs/reports/COORDINATOR-R1.md` 和 `docs/coordination/ADR-002-OFFICIAL-CODER.md`。

把 Coder 服务端接到 lab-policy：在**工作区构建事务内**做准入、预留与绑定，
并把 `/api/v2/lab/platform` 以同源方式暴露给网页与 CLI。

本目录只交付**可重复应用的 overlay**，不改 `cluster-dashboard/integrate.py`、
`build.sh` 或导航；由统筹在集成分支接线。

## 应用顺序

```sh
# 1. 解包固定上游源码（不要对已打补丁的源码重复套补丁）
tar -xzf coder-v2.38.7.tar.gz --strip-components=1 -C "$CHECKOUT"

# 2. 先应用既有 lab 定制
python3 deploy/coder-pilot/cluster-dashboard/integrate.py "$CHECKOUT"
git -C "$CHECKOUT" apply --unidiff-zero deploy/coder-pilot/cluster-dashboard/kubernetes-dependencies.patch
git -C "$CHECKOUT" apply --unidiff-zero deploy/coder-pilot/cluster-dashboard/workspace-ux.patch
git -C "$CHECKOUT" apply --unidiff-zero deploy/coder-pilot/cluster-dashboard/local-accounts.patch
git -C "$CHECKOUT" apply --unidiff-zero deploy/coder-pilot/cluster-dashboard/password-length.patch

# 3. 再应用本 overlay（幂等，可重复执行）
python3 deploy/coder-pilot/extensions/policy-bridge/apply.py "$CHECKOUT"
python3 deploy/coder-pilot/extensions/policy-bridge/apply.py --check "$CHECKOUT"

# 4. 构建（沿用既有 build.sh 的 Go/Node 版本与 tag）
sh deploy/coder-pilot/cluster-dashboard/build.sh "$CODER_SOURCE_ARCHIVE" "$NEW_BUILD_DIR"
```

顺序可以互换：overlay 在 `/buildinfo` 锚点**之前**插入，`integrate.py` 在之后插入，
两者都要求锚点唯一，先应用哪个都不会破坏另一个。

## 插入点（只有三处，均有唯一锚点断言）

| 文件 | 位置 | 作用 |
| --- | --- | --- |
| `coderd/wsbuilder/wsbuilder.go` | `buildTx()` 中 `checkRunningBuild()` 之后 | 解析最终参数并调用准入；不通过则整个构建事务失败 |
| `coderd/wsbuilder/wsbuilder.go` | `Build()` 成功返回前 | 预留转占用 + 登记可信绑定 |
| `coderd/coderd.go` | `/buildinfo` 路由前 | 初始化 gate，挂载 `/api/v2/lab/platform` |

新增文件：`coderd/labpolicy/gate.go`、`coderd/wsbuilder/labpolicy.go`。

## 身份传播

```
浏览器/CLI → Coder apiKeyMiddleware → apiKey.UserID (UUID)
                                    ↓
                     gate 用 HMAC 签名 (method, path, ts, nonce, subject, admin, sha256(body))
                                    ↓
                          lab-policy 校验签名与 nonce，主体不可伪造
```

- 浏览器提交的 `X-Lab-*` 头在代理处被丢弃。
- `admin` 由 `api.Authorize(r, ActionUpdate, ResourceDeploymentConfig)` 判定，等同于 Coder owner。
  首期把 Coder owner 视为 `Platform Admin`，由 lab-policy 自己的审计记录；后续可改为独立白名单。
- service 之间使用同一密钥，靠 `X-Lab-Service` 区分。

## 覆盖范围

| 路径 | 是否经过 gate |
| --- | --- |
| 原生网页 start/restart/update | 是（`postWorkspaceBuildsInternal` → `wsbuilder`） |
| CLI `coder start/restart/update` | 是（同一 REST 路径） |
| 新建工作区 | 是（`createWorkspace` → `wsbuilder`） |
| autostart / autostop | 是（`lifecycle_executor` → `wsbuilder`） |
| 编排 child build | 是（`wsbuildorchestrator` → `wsbuilder`） |
| stop / delete | **不拦截**（释放容量不应被额度阻止） |

## 故障行为

| 情况 | 行为 |
| --- | --- |
| lab-policy 不可达 / 签名失败 | `503`，构建不创建（fail closed） |
| 准入拒绝 | 返回对应 `BuildError`，网页显示具体原因 |
| 参数无法解析 | `400`，不猜规格 |
| Complete 失败 | 不阻断构建；预留由 600s 清扫回收，账本与真实对象由对账发现 |

## 已覆盖的生命周期

| 构建 | 行为 |
| --- | --- |
| create / start / update | 准入 → 预留；成功后 commit + 登记 binding |
| restart（规格不变） | 复用已 commit 的预留，不重复计账 |
| update（规格变化） | 同事务释放旧预留、按新规格预留，工作区块只计一次 |
| stop / delete | commit 后调用 `workspaces/{id}/released`，归还占用；保留 Home/PVC/binding |
| 构建失败 | 调用 release 释放预留；崩溃由 600s 清扫兜底 |

## 已知限制（见 `docs/reports/W2.md`）

- binding 按冻结的 `lab-ws-<8hex>` 登记，当前模板仍用共享 Namespace；
  W3 落地每用户 Namespace 后才会与真实 Pod 对齐（暂无人消费）。
- 未在本机编译整个 Coder：离线 Node 是 Mac arm64，Linux amd64 的 Node 24.14.0 未安装。
  overlay 的锚点与幂等性已用真实归档验证，完整构建标记为「待联合验收」。
