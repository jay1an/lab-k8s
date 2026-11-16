# W2 R8P：真实初始化、真实模板打包与阶段文件收尾

分支 `worker/w2-round6-auth-evidence`，实现提交 `317e150`。仅本机/离线；无集群写/真实库/账号。

## 1. 阶段降级不残留

- 每次 `--render` 在**校验前**清掉该输出目录的已知生成文件；`activation_budget.sql` 只在
  Home/准入/namespace 证据齐全时写入。
- 实测：先 ready 输出 `activation_budget.sql`，同目录再渲染 pending/publish:false →
  文件删除；非法配置重渲染 → 目录为空（exit 1），不会把旧 ready 留作本次结果。
- 初始 `seed.sql` 预算仍全 0；激活预算只出现在 `activation_budget.sql`。

## 2. 真实模板发布

`identity/publish_template.py` 现在打包**已有** `deploy/coder-pilot/workspace`：

- 包含 `main.tf`、`check-gate.sh`、`.terraform.lock.hcl`、`assemble-jupyterlab.py`、
  `requirements-jupyterlab.lock`、`vscode-web.Dockerfile`、`tests/gate.tftest.hcl`；
- 打包前断言真实接线：`hashicorp/kubernetes`、`hashicorp/external`、
  `data "external" "lab_policy_admit"`、helper、`personal_homes`；
- dry-run 输出 tar 路径/文件表/SHA-256（本次 `c55dc8db…02df8`）与 helper
  `/opt/lab/runtime/bin/lab-policy-helper`；tar 写入指定 `--outdir`，不落源码树。
- `--apply` 强制要求 **owner + member** 两个 token：上传真实 tar、templateversion、
  poll `organizations/<org>/provisionerjobs/<id>` 至 succeeded、创建模板、回读 template/
  version ID；member PATCH 必须 403/404，或固定 500 且 detail 精确为
  `execute transaction: update template metadata: unauthorized: rbac: forbidden`，
  并核对 description 未变。没有“可选校验”。
- 未执行真实 import：本机无候选 provisioner/Kubernetes 与真实镜像 digest；协议 dry-run
  不能冒充集群导入成功。

## 3. 从零 IdP/Coder 初始化

`identity/bootstrap_identities.py`：

- 输入同一 candidate YAML 的 `idp` 与两个 `identities`（不硬编码用户名）；校验安全用户名、
  reserved email、5 位密码。
- dry-run 输出 realm/client/redirect/post-logout/两用户；不打印密码。
- 顺序：IdP bootstrap admin token（`IDP_ADMIN_TOKEN`）→ 创建 realm/client（生成或使用
  `LAB_IDP_CLIENT_SECRET`，写入 `--secret-out` 0600）→ verified email + 5 位 Keycloak 用户 →
  Coder owner token（`CODER_ADMIN_TOKEN`）创建 `login_type=oidc` 用户并输出实际 UUID →
  之后才启用 OIDC-only。未提供 token/密码的 apply 失败关闭。
- 未执行 apply 到真实 IdP/Coder：无生产 PG/TLS/镜像；dry-run exit 0。

## 4. Keycloak 生产启动验证

本机隔离验证（非 start-dev/H2）：

- 使用官方 `kc.sh start` + 随机 PostgreSQL 库（`--db=postgres`、`--http-enabled=true`、
  `--hostname-strict=false`）+ 随机端口；
- `/health/ready` **200**，master admin token **200**，创建新 realm **201**，回读 **200**；
- 容器清单已挂 `data:/opt/keycloak/data`、`/tmp` emptyDir，readOnlyRootFilesystem 下可写；
  probes 用 management 9000 `/health/ready`、`/health/live`。
- 未在容器/readOnly FS/真实 TLS 下运行；OCI image digest 与 `lab-idp-tls` 仍是 blockers，
  精确容器命令在 `identity/keycloak.yaml`，不冒充集群通过。

## 5. 导出与 W3 消费

`identity/export_manifests.py <candidate.yaml> --outdir <dir>` 输出并计算 SHA-256：

`policy.yaml`、`idp.yaml`、`idp-init.yaml`、`coder-oidc-only.patch.yaml`、`SECRETS.md`、
生成的 `logout-config.json`（issuer/client/end_session/post_logout_redirect_uri）与
`manifest.json`（files/hash/blockers/deployable）。本次 blockers 明确为
Policy/IdP 镜像 digest（+ 未提供 TLS/DB Secret），不伪造 digest。

## 6. NetworkPolicy 与实际入口

- Policy public Service 计划 NodePort **30082**；internal 8100 仍 ClusterIP。
- 删除不存在的 `ingress-nginx`/`lab-gateway-candidate` 放行；**public 8099 暂不开放**，
  等 W3 给出共同 host Caddy/NodePort 的精确 node CIDR/来源后再加规则；不填任意 CIDR。
- IdP NetworkPolicy 仅允许 Coder namespace 访问 8080（token 端点），management 9000
  不公开；浏览器路径同样等 W3 来源，默认拒绝。

## 7. 验证命令/结果

```sh
# 降级残留
cluster_inputs.py stage-c --render /tmp/act && cluster_inputs.py pending --render /tmp/act
# readiness/文件为空
# 模板打包
publish_template.py stage-c --outdir /tmp/tp   # exit 0, sha256 c55dc8db…
# 身份 dry-run
bootstrap_identities.py stage-c --secret-out /tmp/bs/client-secret  # exit 0
# 导出
export_manifests.py stage-c --outdir /tmp/w2-export  # exit 0, blockers listed
```

未执行：真实模板 import/member RBAC（无 cluster/provisioner）、真实 IdP/Coder apply、
readOnly 容器/TLS、Home/准入/模板发布/激活、镜像导入、W3 合并后的最终部署。

当前 4320 候选 (`cand-d0a92463f0`, 源码 2ac1b8a) 未改、未重启，TTL 到 21:26:39 SGT。
