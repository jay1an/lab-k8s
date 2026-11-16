# W2 R8F：OIDC-only 候选、退出配置与可消费阶段输入

分支 `worker/w2-round6-auth-evidence`，实现提交 `2ac1b8a`。仅回环合成，无集群/真实库/账号。

## 1. Coder 仅 OIDC

- 私有 bootstrap：先用 password 启一次，创建 owner/两个 OIDC 用户（`login_type=oidc`）与 RO token；
  停止后同一随机库同端口重启最终配置：
  `--disable-password-auth --external-auth-github-default-provider-enable=false
  --oauth2-github-default-provider-enable=false --oauth2-github-allow-signups=false
  --oidc-sign-in-text "使用实验室身份服务登录"`。
- 实测 `/api/v2/users/authmethods`：`password.enabled=false`、`github.enabled=false`、
  `oidc.enabled=true`、`signInText` 为中文；直接登录页不再出现三选一。
- `ALLOW_SIGNUPS=false`；五个成员/管理员五位密码与 UUID 仍由实际 Keycloak OIDC 登录校验。

## 2. IdP 退出回跳

- 仅本次 realm/client 设置 `post.logout.redirect.uris = <public_origin>/lab/signed-out`；
  实测 Keycloak client 属性一致。
- 私有 `logout.json`（0600）给出 issuer、client_id、`end_session_endpoint`、固定回跳；
  handoff 字段未增改。W4 真实浏览器退出/再次输密码仍待验收；本轮只完成配置与协议自检。
- 原 4302 未改；新 run 使用 4320。

## 3. Policy 清单必要输入

- `lab-policy.yaml` 增加同 namespace Secret 引用：
  `LAB_POLICY_DATABASE_URL`、`CSRF_KEY`、`CODER_TOKEN`、`RUNTIME/STORAGE/PROVISIONER_TOKEN`、
  `RESOURCES_TOKEN`；`CODER_URL` 为 `http://coder.lab-coder-official.svc.cluster.local:3000`，
  public/internal 8099/8100、AllowedOrigins 与 Coder access URL 同值。
- `audit_deploy.py` 区分 `value`/`valueFrom`：缺项、空值、错 Secret/key、literal DB/token、
  错端口/来源均失败；不再因“存在 DATABASE_URL 键”误判。
- 当前唯一 blocker 仍是镜像 `sha256:REPLACE_ME`（audit exit 1），不填假 digest。

## 4. 单一阶段契约（合并旧/新 schema）

- `cluster_inputs.py` 支持 `LabClusterCandidate`，并可用 `--from-platform` 把旧
  `LabPlatformCandidate` + `cluster` 块适配为同一合同；已用合成 fixture 跑通。
- 阶段循环已拆开：两 UUID 已知、模板未就绪时：
  - `w1_inputs.json` / `w3_inputs.json` → `state=infrastructure_ready`，
    `stages={identities_known:true, home/namespace_inputs_ready:true, template_published:false,
    member_start_enabled:false}`；
  - `template_state=blocked_no_template`，不阻断 W1 Home/W3 namespace 准备。
- 阶段 A（无 UUID）→ exit 2 blocked；模板齐全 → `published`、`member_start_enabled=true`。
- 初始零额度 → Home Ready → 准入就绪 → 模板发布 → 正式预算的顺序写入 `stages`，不把
  `identity_evidence.verified=true` 当整体 ready。

## 5. URL/ACL/seed/登记

- 校验：issuer/callback/AllowedOrigins 均拒绝 userinfo（含空 `@`）；callback origin 必须等于
  Coder access origin；AllowedOrigins 恰好一条；https 默认端口归一。
- 模板 ACL：`allowed_member_roles == ["member"]`、`editable_by_members=false`、
  helper/admission required；成员无模板编辑权。
- 用户名/email 规范化正则，seed SQL 字符串转义；引号/非法用户名被拒。
- `registration_check.py` 要求外层 workspace_id/build_id、binding 的 build_id 与之一致、
  template/version 固定、namespace=`coder-u-<owner>`、来源 evidence 含 Coder API + Policy DB
  查询时间；caller 自报 `verified/labels` 被拒。
- 负例：wrong owner/template/version/namespace、缺 workspace/build、binding build 不一致、
  缺 source、caller verified、issuer userinfo、callback 异源、双 origin、member ACL、引号用户名
  全部失败；有效 fixture 通过。

## 6. 当前活的候选

- run：`/home/jay1an/coder/worktrees/w2-round6-auth-evidence/target/identity-candidate/cand-d0a92463f0`
- handoff：同目录 `handoff.json`（0700 目录；handoff/logout/fixtures 0600）
- source_ref：`2ac1b8a2ee7f4dfc05588bce5e3bade7c552103e`
- public：`http://127.0.0.1:4320`；coder api `:49529`；policy `:38625`；
  issuer `:53541/realms/lab-candidate`
- 到期：`2026-11-16T13:26:39Z` = **2026-11-16 21:26:39 SGT**
- launcher PID：`2923473`；停止 `kill -TERM 2923473`；会撤 ready 并清理本次库/进程。
- `logout.json` 提供 W4 退出字段；`browser-fixtures.json` 仅在本次 0600 目录。

## 7. 给 W1/W3 的消费命令

```sh
cd deploy/candidate-config
python3 cluster_inputs.py <candidate.yaml> --render /out        # 阶段契约
python3 audit_deploy.py                                        # 清单审计
python3 registration_check.py <candidate.yaml> <observation.json>
```

- W1：消费 `w1_inputs.json`（UUID、Home 容量、quota）；模板状态不阻断 Home。
- W3：消费 `w3_inputs.json`（仅两 UUID 的 selector、template/version、listeners、IdP）。
- W4：只读 handoff/logout 公开字段与 fixtures 用于测试，不读 token/password。

## 8. 未执行

真实浏览器退出/再次登录、集群准入/模板/Home、镜像真实 digest、TLS/网关、真实账号/库。
自检为 HTTP 协议与真实 Policy 进程；不声称端到端或生产通过。
