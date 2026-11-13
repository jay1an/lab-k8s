# lab-policy 部署清单

**本目录只包含可审查的清单，W2 不执行部署。** 所有 apply、数据库迁移、
Secret 写入与镜像导入都属于「待联合验收」的集群写操作。

## 构建镜像

```sh
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -o lab-policy ./cmd/lab-policy
docker build -t registry.lab.internal/lab-policy:1.0.0 .
docker push registry.lab.internal/lab-policy:1.0.0
# 记录 digest，并把清单里的 sha256:REPLACE_ME 换成真实 digest
```

镜像导入与推送需要宿主机权限，属于待验收步骤。

## 数据库

1. 准备独立 PostgreSQL 实例与 `labpolicy` 角色（不要复用 Coder 的库）。
2. 服务启动时自动执行 `migrations/*.sql`（`schema_migrations` 记录版本，可重复启动）。
3. 按 `seed.example.sql` 写入真实模板 UUID 与池定义。

## 顺序

1. 创建 `lab-policy` Namespace 与 Secret（值用随机生成，不落 Git）。
2. apply Deployment/Service/NetworkPolicy。
3. 确认 `GET /healthz` 就绪、`GET /api/v2/lab/platform/meta` 返回契约版本。
4. 再给 Coder 注入 `LAB_POLICY_URL` / `LAB_POLICY_BRIDGE_SECRET` / `LAB_POLICY_BRIDGE_ID`
   并滚动更新（桥在未配置 URL 时不启用，便于灰度）。
5. 用一个测试账号走 建号 → Home Ready → CPU 工作区 → GPU 拒绝 → 申请 → 批准 → 启动。

## 回滚

- 先移除 Coder 的 `LAB_POLICY_URL` 并滚动更新：gate 关闭，回到未接管的 Coder。
- 保留 `lab-policy` 数据库与 Secret（审计与授权记录不能删）。
- 再回滚 Deployment 镜像 digest。
- 不删除 Home、PVC、workspace_bindings 或 audit_events。
