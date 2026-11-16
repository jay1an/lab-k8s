# W2 R8J：阶段激活、集群身份配置与 Policy 入口对齐

分支 `worker/w2-round6-auth-evidence`，实现提交 `256081b`。仅离线/合成验证，无集群/真实库/账号。

## 1. 阶段判据与初始 seed

`cluster_inputs.py` 已分开“身份已知 / 模板发布 / 激活”：

- `templates_ready` 只在 `publish:true` 且 version_id 存在时为真；`publish:false` 不再产生
  `template_published=true`。
- `member_start_enabled` 只在 **Home Ready + admission_ready + namespace_ready 均有外部证据**
  （`activation.evidence_ref/observed_at`）且模板已发布时为真。
- `seed.sql` 初始预算全部为 0（cpu/memory/gpu/workspaces/home），只写 subjects + admin；
  正预算只出现在 `activation_budget.sql`，且仅激活证据齐全时生成。
- 输出新增 `activation_plan.json`（state/requirements/evidence）；前置 seed 与激活分离。

实测：

| 配置 | template_state | member_start | activation_budget | seed 预算 |
| --- | --- | --- | --- | --- |
| publish=false | blocked_no_template | false | 无 | 0 |
| publish=true，无激活证据 | published | **false** | 无 | 0 |
| publish=true + Home/准入/namespace 证据 | published | **true** | 有 | 初始仍 0，激活文件正预算 |

## 2. CLI 与导入一致

- 删除尾部重复 `main()` 与旧二元返回值解包；现在仅一个 `main`，render 返回
  `(files, identities_ready, templates_ready, activation_ready)`。
- `--check`/`--render`/`--from-platform` 使用同一路径；`python3 -c "import cluster_inputs"` 不再
  覆盖 CLI 行为。既有 21 项拒绝判据保留（负例仍全过）。

## 3. 集群 IdP / Coder OIDC-only 配置

`deploy/candidate-config/identity/`：

- `keycloak.yaml`：`lab-idp-candidate`、官方 `start`（非 dev/H2）、Postgres
  `postgres.lab-candidate-r8.svc:5432/keycloak_candidate_r8`、TLS Secret 挂载、
  admin/DB 均 Secret 引用、Service/NetworkPolicy；镜像 digest 为明确 `REPLACE` blocker。
- `realm-client.yaml`：仅新 realm `lab-candidate`，`passwordPolicy=length(5)`、zh-CN、
  signup=false、client `coder` 精确 callback 与
  `post.logout.redirect.uris=https://coder-candidate.lab.internal/lab/signed-out`；
  用户不在 ConfigMap 中。
- `coder-oidc-only.patch.yaml`：`--disable-password-auth`、关闭 GitHub default/external、
  `--oidc-allow-signups=false`、issuer/client/scope/email-domain、中文 sign-in text、
  public access URL；client secret 只 Secret 引用。
- `bootstrap_identities.py`：operator-run，默认 dry-run；强制 5 位密码、`login_type=oidc`、
  reserved email，输出实际 Coder UUID，不打印密码。dry-run 已实测 exit 0。
- `publish_template.py`：默认 dry-run；`--apply` 用 owner token 上传/导入/创建模板，并在
  提供 member token 时校验其 PATCH 模板被 403/404 拒绝。dry-run 已实测 exit 0；
  导入 job 轮询 `organizations/<org>/provisionerjobs/<id>`。

`SECRETS.md` 列出所有 Secret/key 及跨 namespace 显式投影命令；Policy 不允许跨 namespace
直接引用。

## 4. Policy 入口与 W3 对齐

- public Service 改为 NodePort **30082**（联合布局；现场需先查占用），internal 8100 仍
  ClusterIP 且不暴露。
- NetworkPolicy 删除只放行不存在的 `ingress-nginx` 规则；public 8099 仅允许 W3 候选网关
  namespace `lab-gateway-candidate`。W3 必须创建/标注该 namespace，或按最终 NodePort/host
  路由替换 source；在此之前 8099 默认拒绝，不放开任意来源。
- `audit_deploy.py` 仍只报镜像 digest 一个 blocker；新增 Secret 输入缺失/错引用/literal 均会失败。

## 5. 给 W1/W3 的消费

```sh
cd deploy/candidate-config
python3 cluster_inputs.py <candidate.yaml> --render /out
python3 audit_deploy.py
python3 identity/bootstrap_identities.py --coder-url ... --org-id ... [--apply]
python3 identity/publish_template.py <candidate.yaml> --coder-url ... --org-id ... [--apply]
```

- W1：`w1_inputs.json`（UUID、Home 容量、quota；不含 READY 断言）；
  `seed.sql` 零预算，Home Ready 后再用 `activation_budget.sql`。
- W3：`w3_inputs.json`（两 UUID selector、template publish/version、listeners、IdP
  issuer/callback/post-logout）；IdP/Coder 清单与 patch 同源。
- W4：保留 R8F 的 4320 活候选与 `logout.json`（0600），本轮不重启、不改其 handoff。

## 6. 未执行

真实集群 apply/dry-run、真实 Keycloak/PG/TLS、镜像 digest、模板实际导入、Home/准入、
真实账号/库、网关/DNS。R8J 仅完成可执行配置与离线判据；当前 4320 候选不改。
