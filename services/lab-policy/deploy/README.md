# lab-policy 部署清单（R6 候选口径）

**本目录只包含可审查的清单，W2 不执行部署。** apply、数据库迁移、Secret 写入、
镜像导入都属于「待联合验收」的集群写操作。

当前发布形态是 **官方 Coder API + 受控模板 helper + Runtime 最终准入**。
旧的进程内 bridge / HMAC 信封已停用，不得再注入 `LAB_POLICY_BRIDGE_SECRET`。

## 评审入口：候选配置

配置先用 `deploy/candidate-config/validate_candidate.py` 校验并离线渲染：

```sh
python3 deploy/candidate-config/validate_candidate.py --check candidate.yaml
python3 deploy/candidate-config/validate_candidate.py candidate.yaml --render rendered/
```

拒绝占位符、全零/非 v4 UUID、未显式端口的公开 origin、嵌套 app wildcard、
不匹配的 AllowedOrigins、字面凭据、示例/测试 Secret 名、开放的 premium 池、
未登记模板。渲染产物只有 `policy.env`（Secret 引用）、`summary.json` 与 `seed.sql`，
不包含任何 Secret 值，默认不 apply。

## Secret 键引用

| Secret | Key | 用途 |
| --- | --- | --- |
| `lab-policy-db` | `url` | Policy PostgreSQL DSN（独立于 Coder 库） |
| `lab-policy-csrf` | `key` | CSRF 签名密钥（≥32 字节） |
| `lab-policy-tokens` | `runtime` / `storage` / `provisioner` | 内部接口三角色 Bearer |
| `lab-resources-read` | `token` | 读取 W1 资源服务的只读 Bearer |

这些值不进入 Git、不写入镜像层，也不出现在 Pod JSON 输出中。
`LAB_POLICY_BOOTSTRAP_ADMIN` 是首个平台管理员的 UUID（来自配置），不是 Secret。

## 构建

```sh
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -o lab-policy ./cmd/lab-policy
# 镜像必须按 digest 固定；文件 SHA 不等于 OCI digest。未构建时如实标注“待构建”。
```

## 数据库

1. 独立 PostgreSQL 与角色（不要复用 Coder 的库）；候选使用 `lab-platform` 下的独立库。
2. 服务启动自动执行 `migrations/*.sql`（`schema_migrations` 可重复启动）。
3. 用渲染出的 `seed.sql` 写入池与模板映射；模板 UUID 必须是已核验的 v4。
4. 恢复核验使用 `scripts/verify-candidate-db.py`，比较不可变 ID、Home 绑定、
   workspace revision、reservation、grant 与 template map，不能只看行数。

## 部署顺序

1. 创建 `lab-policy` Namespace 与上表 Secret。
2. apply Deployment/Service/NetworkPolicy（公共 8099、内部 8100 分 Service）。
3. `GET /healthz` 就绪，`GET /api/v2/lab/platform/meta` 返回契约版本。
4. 用候选配置注入 Policy 的 Coder 内部地址、公开 origin、app wildcard、
   AllowedOrigins 与 Resources 地址；**不需要也不允许**再给 Coder 注入 bridge 相关变量。
5. 受控模板接入 helper：provisioner 环境提供 `LAB_POLICY_INTERNAL_URL` 与
   provisioner 角色令牌；确认所有受管工作负载依赖 gate。
6. 用合成账号走 建号 → Home Ready → CPU 工作区 → GPU 拒绝 → 申请 → 批准 → 启动 → 停止退账。

## 故障与回滚

- **故障时 fail closed**：Lab API 不可用则拒绝新创建/扩大/重启；已运行工作区保留，
  stop/delete 与已确认释放继续走 Runtime，不因 Lab API 故障被阻断。
- 回滚**不是**“移除 URL 关闭 gate”。正确回滚：回滚 Policy/模板到上一个已审阅版本，
  保留 `lab-policy` 数据库、Secret、审计、Home、PVC 与 `workspace_bindings`。
- 不要删除 Home、PVC、配额注册表、reservation 或 audit；不要以放开准入/网络恢复。
- 数据库回滚只恢复 Policy 自己的库，不触碰 Coder 库；恢复后用上面的核验脚本比对。
- 镜像回滚到上一 digest；模板回滚要同时恢复 helper 版本与 provisioner 令牌引用。

## R6F 配置接缝

- 内部地址必须是 `coder.<namespace>.svc.cluster.local` 且端口等于 `coder.port`（候选 3000）。
- 公开 origin 省略/带 `:443` 等价；app wildcard 允许嵌套应用子域。
- 三角色令牌可用 `LAB_POLICY_RUNTIME_TOKEN`/`STORAGE_TOKEN`/`PROVISIONER_TOKEN` 分别来自
  各自 secretKeyRef；旧的逗号合并形式仍兼容。
- 所有 Secret 必须位于 Policy namespace；跨 namespace 引用无效，只读 Coder token 需复制。
- 镜像 digest 缺失时 summary 标记 `deployable=false` 且不生成 deployment patch。
