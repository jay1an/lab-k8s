# W3 R8X：官方配置、证书链与最终实际对象

状态（2026-11-16）：**准备完成；未 apply、未导入、未改 DNS/TLS/网关。**
已安全合入共同版本 `coordination-round8-execution-review-v1`（中央 `87e5e4a`，产品 `4364af1`），
保留 W3 自己全部工作；合流提交 `192f461`。

| 项目 | 值 |
| --- | --- |
| 分支/工作树 | `worker/w3-round6-joint` / `/home/jay1an/coder/worktrees/w3-round6-joint` |
| 合流 | `192f461`（merge `87e5e4a`） |
| 消费的 W2 | `deploy/candidate-config/identity/coder-oidc-only.patch.yaml`（同一份 args/env，不是等价重写） |
| 消费的 W1 | `deploy/platform/new-pilot/postgres-candidate.yaml`、`deploy/candidate-artifacts/runtime-pvc.yaml` |
| 消费的 W4 | `deploy/lab-portal-candidate/k8s` |
| 报告 | 本文件 |

## 1. 官方 OIDC 配置（不再自写等价项）

- 删除无效的 `CODER_DISABLE_SIGNUP`；改用官方解析的 `CODER_OIDC_ALLOW_SIGNUPS=false`、
  `CODER_OIDC_SCOPES=openid,profile,email`、`CODER_OIDC_EMAIL_DOMAIN=users.coder.invalid`、
  `CODER_OAUTH2_GITHUB_DEFAULT_PROVIDER_ENABLE=false`。
- `render.sh` 现在**合并 W2 的 `coder-oidc-only.patch.yaml`**：`--disable-password-auth`、
  `--oidc-allow-signups=false`、`--oidc-scopes=openid,profile,email`、issuer、email-domain、
  签名文案、`--access-url` 均来自该 patch；client secret 引用也改成 W2 的
  `lab-coder-oidc/client_secret`。patch 缺失或与 access URL/issuer 不一致 → 拒绝渲染。

用固定官方 `coder v2.38.7 server --write-config` 解析最终 env+args（不启动服务、不读现有 Coder）：

```text
exit 0；oidc.allowSignups=false；scopes=["openid","profile","email"]；
issuerURL=https://idp-candidate.lab.internal/realms/lab-candidate；
emailDomain=["users.coder.invalid"]；oauth2.github.defaultProviderEnable=false
args: server --disable-password-auth … --oidc-allow-signups=false --oidc-scopes=openid,profile,email
```

## 2. TLS：链、私钥、精确 SAN、有效期

`render-pilot.sh` 现在对 `--tls-dir` 做完整校验：`openssl verify` 验证 CA→serving 链、
公钥比对确认 `tls.key` 与 `tls.crt` 匹配、SAN 必须恰好是 runtime 服务名（多余 SAN 拒绝）、
`-checkend 60` 验证有效期；任一失败 → exit 1 且**删除旧的 `pilot-admission.yaml`**。
未指定 `--tls-dir` 时生成与 `certs/secret.sh` 同一次的材料，Secret 与三个 `caBundle` 同源。

实测：

```text
正常同套证书             exit 0，pilot-admission.yaml 存在，3 个 caBundle 非空且相同
A 证书 + B CA            exit 1，无 apply 文件
A 证书 + B 私钥          exit 1，无 apply 文件
对已成功的输出目录再用不存在的 tls-dir   exit 1，旧 apply 文件被删除
```

## 3. 全平台引用与顺序

`render-platform.sh` 新增两类**显式证据输入**，缺失即阻断：

- `--existing-objects`：kind/namespace/name/reason/source 清单，用于已在现场的 Namespace 或私有 Secret；
  每个 namespaced 对象必须有同名 Namespace（bundle 内或证据），每个 Secret 引用必须解析到
  bundle 内的 Secret（含所需 key）或证据对象；
- `--image-provenance`：镜像 → `sha256` + `source_ref` 映射；64 位摘要字符串本身不再算来源证明；
- `--runtime-image`：Runtime 镜像必须是固定摘要（base 清单里的 tag 不会被放过）。

真实 producer 路径（未加证据）→ exit 1、无 `stage-A.yaml`；补合成镜像/证据后 46 objects、
`deployable=true`（**合成外部输入，仅正对照，不代表现场可部署**）。旧 `stage-A.yaml` 在任何
失败（含早期参数/解析失败）下都会被删除。

Policy 的 required kinds 已按真实用途对齐（源码无 ServiceAccount，已不要求）；PG 的 Secret
名以最终实际输出为准，不混用静态样例。

## 4. 实际入口对象

`deploy/coder-candidate/network/pilot-network.yaml` 已作为阶段 A 的 `network` 组件合入最终对象：

| 公开端点 | 实际 Service | NodePort |
| --- | --- | --- |
| Coder | `coder-public` | 30080 |
| Portal | `lab-portal-candidate-public` | 30081 |
| Policy public | `lab-policy-public`（W2） | 30082 |
| IdP | `keycloak-public`（仅 8080） | 30083 |

每个 Namespace 附带只允许 `10.0.0.0/24`（host 网关）访问的 NetworkPolicy。IdP 的管理端口
9000 **不发布**；Caddy 路由沿用已通过的 `caddy-routes.caddyfile`（未重写）。

## 5. 阶段与就绪门槛

阶段 A 命令已改为：先建 Namespace → 再 apply TLS Secret → `render-platform --stage A`
（带证据与 provenance）→ apply `stage-A.yaml`。缺真实输入（镜像摘要/来源、私有 Secret、
证书）时输出精确 blocked 清单，不要求操作员临时补实现。

阶段顺序保持：A 基础服务 → B 两名身份取 Coder UUID（OIDC 关联，不要求等于 IdP sub）→
C 两阶段准入（同 serving CA）→ D 模板/CPU → E 单卡 GPU。初始 compute 额度为 0，Home 与
准入就绪后才激活；只有完整 LIST + `released=true` 才算退账。

回滚顺序未改：记录账本 → 冻结 Coder/外部 provisioner → 等 Pod 退出 → 查控制器 →
按 owner 停负载 → 等 released → 最后停观察者；完全拆准入另列前置证明。

## 6. 证据与边界

```text
官方 --write-config                  exit 0，allowSignups=false、三 scope
TLS 正常/错 CA/错 key/失败旧文件      0 / 1 / 1 / 1（无残留）
平台真实 producer（无证据）           exit 1，无 apply 文件
平台 + 合成镜像/证据                 46 objects，deployable=true（合成，仅正对照）
rollback order                      OK
```

未执行：apply/server dry-run、镜像导入、真实库/账号、NFS/配额、DNS/正式证书/网关写入、
真实终端/IDE 实连。仍阻塞：W2/W4 的真实镜像摘要（policy/keycloak/portal 目前仍是
`REPLACE_*`）、W2 的 `lab-runtime-policy-token` 与身份 bootstrap/RO token 阶段输入、
operator 的证书/DNS/Caddy。最终发布 ref 由统筹冻结后再定版。
