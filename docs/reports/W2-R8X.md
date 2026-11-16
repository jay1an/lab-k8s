# W2 R8X：真实执行路径、来源根与管理 HTTP 边界

分支 `worker/w2-round6-auth-evidence`，实现提交 `1a35b8f`。仅本机合成 API；无集群/真实库/账号。

## 1. publish_template 真正执行

- 修复全部未加引号的 `tv[job][id]`/`tv[id]`/`template[id]` 取值；`--apply` 实际跑通
  upload→templateversion→poll job→create→GET template/version→member PATCH→GET 字段不变→
  结果文件。
- 本机有限合成 API 实测 exit 0：`template_id=tmpl-1`、`version_id=tv-1`、
  `template_version_job=succeeded`、`member_edit=403`、`description_unchanged=true`；
  tar 为真实 `deploy/coder-pilot/workspace`（main.tf 含 kubernetes/external/
  `lab_policy_admit`/helper），SHA-256 `c55dc8db14ad55a8c866936caeea5d8ab09e92e548c4f5fb492977691fb02df8`。
- job=failed 时 exit 1，且不生成 `template-result.json`；redirect 到未登记 origin 时
  exit 1，目标端口 0 次请求、未收到 token。
- 中央 `r8p-execution-probes.py` W2 项：source-root、bootstrap/publisher redirect、
  bootstrap fresh、unverified existing client 全过（5/5）；后续 admission 为 W3 项，
  脚本因工作树缺 W3 `sources.yaml` 停止，不影响 W2 结果。

## 2. 来源根

- `publish_template.py`/`export_manifests.py` 的 ROOT 改为 `Path(__file__).parents[3]`，
  不再硬编码 worker 路径；`--source-root` 可显式覆盖，但必须存在
  `services/lab-policy`，否则拒绝。
- 中央 probe 验证 `publisher.ROOT == exporter.ROOT == reviewed_checkout`：通过。
- `export_manifests.py` manifest 记录 `source_root`、`source_commit`、`source_dirty`、
  文件 SHA-256、blockers；本次实测 commit `4e4918b…`、dirty=true（未提交测试改动时）。

## 3. 管理 HTTP 客户端

新增 `identity/httpclient.py`：

- 只允许登记的精确 `(scheme, host, port)`；拒绝 userinfo/未知 origin；
- 自建 `NoRedirect`，任何 3xx 在二次请求前拒绝；token 只发往初始 origin；
- bootstrap 用 `Authorization: Bearer`（IdP），Coder 用 `Coder-Session-Token`。

实测：bootstrap/publisher 被 302 到第二回环端口时均 exit 1，目标 hits=0，未收到合成 token
（中央 probe 与本地 selftest 一致）。

## 4. 409 与 secret 生命周期

- realm 409：仅当回读 `attributes.lab_candidate=r8-candidate`、5 位策略、zh-CN 完全匹配才复用；
- client 409：回读 redirect/post-logout；**secret 无法由 admin API 读回 → 直接失败关闭**；
  在创建任何 Coder 行之前停止；
- user 409：回读 email + emailVerified 必须匹配，否则失败；
- client secret 只保存在内存，全部成功后才写 `--secret-out`(0600)；文件已存在则拒绝覆盖，
  失败不会改坏旧 secret；
- 实测：不同 client 配置 409 → exit1、Coder hits=0、无 secret 文件；fresh → exit0、
  2 个 Coder 行、secret 0600；重复运行 → exit1，不覆盖。

## 5. 初始化顺序与 W3 消费

1. 起新 PG/IdP；从 Secret 取得 IdP bootstrap admin token（`IDP_ADMIN_TOKEN`）。
2. `bootstrap_identities.py --apply` 创建 realm/client/verified 5 位用户；
3. 私有 Coder owner bootstrap 取得 `CODER_ADMIN_TOKEN`，创建 `login_type=oidc` 用户并输出 UUID；
4. 用 owner 签发精确 RO scopes token；重启 Coder OIDC-only（`--disable-password-auth` 等）；
5. 成功后 secret 写入私有目录，project 到 `lab-coder-oidc/client_secret`（见 SECRETS.md）。

W3 生成命令：

```sh
export_manifests.py <candidate.yaml> --outdir <dir>
# 读取 manifest.json 的 source_commit/dirty/files.sha256，消费 policy.yaml/idp.yaml/
# idp-init.yaml/coder-oidc-only.patch.yaml/logout-config.json/SECRETS.md
```

本次导出 blockers 仍为 Policy/IdP 镜像 digest 与 TLS/DB Secret；不伪造。

## 6. 未执行 / 边界

真实 Kube 模板 import、真实 IdP/Coder apply、容器 readOnly/TLS、Home/准入/激活、镜像导入、
W3 合流后的部署。当前 4320 候选 (`cand-d0a92463f0`) 未改、未重启、TTL 保持。
