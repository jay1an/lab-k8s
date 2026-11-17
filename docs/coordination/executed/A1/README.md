# A1 已执行配置：服务器通过，Mac 浏览器待联合验收

2026-11-17（Asia/Singapore）。用户已明确批准本阶段，并两次在服务器终端成功执行主机步骤。**不要重跑 A0、新建数据库、first-user、realm/client 或测试账号初始化。** 四 worker 继续暂停。

`a1-effective-nonsecret.yaml` 是统筹从实际 Kubernetes 读取的 **29 个唯一非 Secret 对象**；另有 11 个本轮 Secret 已成功创建，没有把其 value 或实际 token/密码写入 Git。本目录公开 `candidate-ca.crt` 仅是公开根证书，不是签发私钥。该清单包含实际 ClusterIP、镜像 digest、只读 CA bundle 和只引用 Secret 的配置，供后续维护核对，不建议整包重复 apply。

私有执行包：`/home/jay1an/coder/development/target/prepare-a1-68d115ec`，原 31 文件 SHA 保留。实际覆盖项独立保存在 `operational-overrides/`，由本轮证据记录；原准备包未覆盖。部署流程见 [联合清单](../../JOINT-A1.md)，实际结果见 [统筹执行记录](../../../reports/COORDINATOR-A1.md)。

## 当前现状

- 新 Keycloak、官方 Coder、Policy、Resources、中文 Portal 各一副本，均 Running/Ready，当前 Pod 零重启，位于控制节点；A0 PG 仍 Ready/零重启。
- Coder 实际为官方 v2.38.7，明确 `command: [/opt/coder]`；密码/GitHub 关闭、OIDC 开启、禁止自助注册。两个测试身份均是官方 `login_type=oidc`，IdP 五位密码。Lab 管理员仅本轮 `r8-admin` 的 UUID，维护 owner 不等同 Lab 管理员。
- 新账号 `r8-member`、`r8-admin`；其密码只在私有包 `private/browser-accounts.json`，该文件没有 IdP/服务管理凭据。测试额度全零，Home NOT_CONFIGURED，无模板/工作区、Grant、binding 或 reservation。
- 公开入口 `https://coder-candidate.lab.internal/lab/`；IdP `https://idp-candidate.lab.internal/realms/lab-candidate`。只有候选根公开证书需在 Mac 上信任；两候选域名需解析到 `10.0.0.179`。
- Resources 实际读取三节点，两个 T4 节点各报 GPU allocatable=2、被 Pod 申请=0；CPU/内存 requests 与实际 metrics 已接入。逐卡显存/利用率尚无新遥测，显示 unknown，不冒充空闲或伪造显存。此数据不代表工作区创建/配额准入已经验收。

## 两项现场站点修正

1. 官方镜像 Entrypoint 是 `[/opt/coder, server]`。准备清单 args 又带 server，初次实际启动报 `unrecognized subcommand server`。统筹仅修正部署 command，固定 binary/镜像和业务参数不变；源码准备工具已回填，实际 final 以 `operational-overrides/22-coder-oidc-only.yaml` 为准。
2. Coder Pod 经网关做 HTTPS discovery 被原 LAN 来源范围挡为 403。实际 Calico 控制节点 block 为 **172.20.242.0/26**，不是 Node.spec.podCIDR 的 172.20.0.0/24。用户执行定点修正，给该 block 仅放行候选 realm 的 GET discovery/certs/userinfo 与 POST token/userinfo；旧 route、default SNI/证书、管理拒绝保持。新 gateway release 为 `/opt/lab-portal/releases/lab-candidate-a1-68d115ec-oidc-source-v1`，两条新规则本机真实 Caddy/TLS 10/10，通过后实际 Coder discovery/登录也通过。

账号初始化有维护 owner 建好后的检查点；操作工具对官方密码登录返回 201 的预期已修正，通过 `--resume-owner-created` 验证旧 owner UUID 后继续，未重复调用 first-user 或删除账号。原始失败证据保留。协议验证工具适配实际 Keycloak 无 id 的确认表单后成功，未修改前端/身份产品逻辑。

## 证据

私有包 `evidence/`：

- `host-executed.json`、`host-verified.json`、`host-oidc-source-executed.json`：四镜像精确 alias、真实新 CA TLS、网关两阶段执行记录。
- `identity-created.json`、`zero-budgets-verified.json`：真实 UUID、管理员范围、两账号全零额度/NOT_CONFIGURED、0 binding/reservation/grant。
- `live-identity-protocol.json`：**19/19**，真实 canonical HTTPS/标准 CookieJar 的登录、角色、三节点、CSRF 创建/取消、Coder+IdP 退出、另一身份不受影响、重登需密码；`real_browser=false`。
- `A1-SERVER-RESULT.json`：**17/17**，五服务/A0 当前 Pod 健康、12 PV+12 PVC 的 UID/spec/Bound 与写前一致、旧 11 控制器仍停、3 节点 Ready。
- `a1-backup.json`：三候选库 schema/账号后追加一份持久备份，8 文件/7 SHA、pg_restore 目录可读、999:999、目录0700/文件0600；同节点备份，未做本次恢复或异地备份。

真实 Mac 浏览器曾报 `ERR_CONNECTION_CLOSED`；没有忽略证书错误，也没有将它标记为浏览器成功。用户确认使用 macOS，已提供 CA/hosts 配置步骤，等待完成后继续真实网页联合验收。无需重复跑已通过的旧 R6/R7/R8 全套测试。

## R12W4后的当前入口

最新候选gateway已由用户终端更新为 `/opt/lab-portal/releases/lab-candidate-nav-r12w4-fe22521`，仅增加Coder静态资源覆盖，原API/身份/WebSocket路由不变。最新证据与本次UI回退见[当前执行记录](../R12W4/README.md)。若需撤整个A1入口，先运行R12W4的host_step.py --rollback恢复OIDC-source release，再执行下方原A1回退；不要直接用旧脚本操作nav release。

## 当前回滚入口

由于网关已有第二阶段 source 修正，撤整个 A1 入口使用：

```sh
sudo python3 /home/jay1an/coder/development/target/prepare-a1-68d115ec/operational-overrides/host_oidc_sources.py --bundle /home/jay1an/coder/development/target/prepare-a1-68d115ec --rollback
```

这会恢复旧 gateway release 和移除本次 hosts 块，不删镜像、数据库、Secret、PV/PVC。随后如需停止候选服务，只按五个明确的新 Deployment 缩容到 0；不删除 Namespace，不自动恢复旧 11 控制器，不运行原始 first-user/realm 初始化。**本文件是恢复说明，不是让下一位 agent 自行回滚的指令。**

Home/NFS 硬配额、Runtime/准入、受控模板/CPU/GPU、PTY/Jupyter/VS Code、应用通配域名 DNS、旧账号迁移和长期高可用仍未执行。Policy RO token 已通过数据库只读元数据核对，scopes 精确为 workspace:read/template:read/user:read，**到期为2026-11-18 15:03:46 SGT**；用于本轮联合验收，到期前需受控续签/轮换，否则依赖该 token 的 Coder 数据读取会失败。Mac 操作见 [访问步骤](../../MACOS-ACCESS-A1.md)。
