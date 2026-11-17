# A1 候选入口准备验收

日期：2026-11-17（Asia/Singapore）。结论：**部署准备完成；A1 现场执行尚未获得确认，尚未执行。** 具体范围、顺序、证据和保数据回滚见 [A1 联合清单](../coordination/JOINT-A1.md)。

用户完成服务器只读检查，随后明确选择新建独立候选 CA。统筹已在普通用户目录生成新 CA 并签发候选叶证书，未改旧 CA、网关、hosts 或集群。签发私钥没有进入部署包；旧签发私钥的实际位置仍未知，没有宣称丢失或读取其内容。

## 交付

- 私有执行包：`/home/jay1an/coder/development/target/prepare-a1-68d115ec`，0700；私有输入/清单 0600，公开 `candidate-ca.crt` 0644。保留 A0 已用凭据和数据库，未重新生成数据库角色。
- [统筹站点配置工具](../coordination/prepared/A1/prepare_profile.py)：消费冻结镜像与实际地址，生成 29 个唯一非 Secret 对象、9 个静态 Secret。两个动态 Secret 需真实 Coder UUID/RO token，当前不存在，不写假值。预计 A1 共 40 个新对象；Coder 的 bootstrap/final 是同一 Deployment 的有序更新。
- [网关追加逻辑](../coordination/prepared/A1/gateway_profile.py) 与 [主机操作工具](../coordination/prepared/A1/host_step.py)：默认只读，显式执行才导入四镜像、添加两域名、追加候选证书/路由和短暂 restart；校验原配置 hash，失败恢复旧链接/hosts，回滚保留镜像与数据。不重新启动旧 Coder/Portal。
- [官方 API 初始化操作](../coordination/prepared/A1/bootstrap_step.py)：默认 dry-run；先 realm 后 Coder，复用固定 W2 helper 预建两个五位密码 OIDC 身份，签发 24h 精确 RO token、生成真实 UUID 和零额度输入。真实执行尚未发生；不把 dry-run 当成账号/凭据已创建。
- [本机独立验证](../coordination/prepared/A1/validate_profile.py) 与 [只读现场预检](../coordination/prepared/A1/preflight.py)。

## 实际结果

| 检查 | 结果 |
| --- | --- |
| 用户终端 root 只读检查 | 已完成，`private_keys_read=false`，没有修改服务 |
| 新 CA 证书链/三个 DNS 名/公私钥匹配 | 通过；根公开证书 SHA256 `dd4df564360249a7f559251bfda1a5e34333631bb12f5489d4834f9f0d9c14a0` |
| 原网关事实 | 实际 10.0.0.179:443 → ClusterIP，旧三路由保留，unit CanReload=no |
| 本机配置 + 实际 Caddy HTTPS | **36/36**；Cookie/CSRF/Set-Cookie透传、精确路由、管理路径/外部 bootstrap拒绝、旧 route/default SNI保留、漂移拒绝和hosts回滚通过 |
| 当前现场只读预检 | **9/9**；A0 PG Ready/零重启、运行包 Bound、3节点 Ready、旧11控制器仍停，新4NS/静态IP/RBAC名无冲突 |
| 操作工具语法 + bootstrap 两阶段 dry-run | 通过；没有请求真实账号 API |
| A1 Secret/Pod/账号/库schema/镜像导入/网关/hosts | **未执行** |
| 真实 CNI/issuer HTTPS/OIDC浏览器/完整退出 | **未验收**，需 A1 联合执行 |

证据为本地执行包 `inspection/host-summary.json` 与 `evidence/{profile-validation,preflight,candidate-pki}.json`；本机 mock 上游只用于路由验证，生产 Portal 没有注入 fixture。生产资源来自实际 Kubernetes，逐卡遥测不足时显示未知，不从旧演示补数据。

## 执行边界

此前用户确认只覆盖 A0 基础与本次 CA 准备。新服务/两个测试身份/只读集群资源权限/镜像导入/网关和域名映射均另行列入本次具体确认；没有重复索要 A0 范围权限。获准后由用户在服务器终端完成需要交互 sudo 的单一主机操作，统筹继续余下已经批准的步骤，不在对话接收密码或改变 sudoers。

Home/NFS/硬配额、Runtime/准入、CPU/GPU、旧用户迁移、PTY/Jupyter/VS Code 和长期高可用均未实施。本轮不新增 worker，不给原四人重派已过任务，不修改产品 Go/React。电脑需要信任新 CA 并解析两候选域名后才可进行真实浏览器验收。
