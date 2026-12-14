# R45 Nextcloud 统一登录现场准备

2026-12-14（新加坡时间）。目标是普通用户用现有 Keycloak 账号登录门户、Coder 和 Nextcloud，无需再维护网盘密码。用户允许放弃旧 Nextcloud 账号及其个人资料。无需迁移或按同名匹配。此授权仅覆盖旧 Nextcloud 本地账号和对应个人资料，保留 Keycloak 身份、共享目录、外部存储、备份和工作区盘。

## 已执行

中央 scripts/operations/nextcloud-idp-stage.py 默认只读。首次使用 --stage，在现有 lab-candidate realm 上新增禁用的 nextcloud 机密客户端，回调为空，S256、完整组路径 mapper 已回读。现有客户端表示前后一致。启用用户仍为 4 人。五个新组 lab-students、lab-teachers、lab-library-admins、lab-nextcloud-admins、lab-platform-admins 均无成员。未生成第二套人员账号。门户与 IdP discovery 通过内网地址验证 TLS 并返回 200。

Nextcloud 34.0.6 后端 /status.php 返回 200，维护关闭。内网 cloud.lab.apple1ab.site 指向 192.168.1.205，HTTPS 握手失败。现有证书 SAN 只覆盖 coder、idp 和 *.apps。未变更网关、容器、旧账号或文件。

## 待现场执行

控制节点当前用户缺少 Docker socket 权限。由操作者在终端运行 python3 scripts/operations/nextcloud-inspect.py，脚本调用 sudo docker，按宿主机 8080 端口定位容器，输出挂载目标、账号统计、白名单配置项、应用状态和 IdP 连通性。端口选择已做合成测试，尚未在容器内执行。若 8080 指向代理，需另查实际 PHP 容器。独立 cloud 证书沿用现有签发渠道，私钥不进仓库或聊天。

下一步按 deploy/platform/nextcloud/README.md 核验 HTTPS、实际代理来源及容器 DNS。接入 user_oidc 时以 issuer 和 sub 唯一绑定，禁止按邮箱合并。先确认应急管理通道与挂载边界，隔离旧本地身份，核对实际回调后仅开放一个精确地址。先以 R44 普通成员试验，复测同一账号重复登录、无资格拒绝、Coder 登录不变。完成应急管理和新账号验收后，按旧账号清单清理其本地资料，不递归删除存储目录。NAS 授权和门户入口另验。

## 控制节点复核与下一步

操作者回传的 8080 入口为 ra-web，镜像 nginx:1.27-alpine。首次检查在代理层误用 www-data 失败，未执行 occ。修订后的 nextcloud-inspect.py 按 Nginx 上游、共享网络、别名和 PHP 文件选择容器，采用配置文件属主 UID。代理模拟测试通过，真实隔离 Nextcloud 34.0.6 的 occ 统计、配置和外部挂载命令通过。现网 PHP 容器与身份服务连通性仍待回传。

操作者确认本机 acme.sh 使用 DNSPod DNS-01 和 Let's Encrypt，已核对 /etc/cron.d/lab-acme 每日 03:15 调用包装脚本。新增 nextcloud-cert-stage.sh 仅申请并校验独立 cloud 证书，遇已有完整链直接校验，不重签。脚本两层 Bash 语法通过，尚未执行签发。待网关接入时再配置证书安装、权限和续期钩子。现有门户与 VPS 不在修改范围。

## 代理后端已定位

实机 ra-web 上游 app 对应 ra-app（UID 99，34.0.6，PostgreSQL）。5 个数据库账号、2 个用户目录、1 个全局外部挂载，groupfolders 已启用，user_oidc 未安装。数据位于可写 /archive-store/nextcloud-data，另有只读 /archive-ro。未删除账号或文件。

容器 gethostbyname 原样返回 idp 域名，发现服务失败。内网 DNS .205 直查返回 .205，控制节点指定地址并校验 HTTPS 得到 200。已观察到签发进程运行后退出，结果待终端确认。新增 scripts/operations/nextcloud-link-check.sh 仅检查签发状态、代理头、Compose 和容器内 DNS 对照，不申请证书。Bash、PHP 与 Python 语法通过，待实机执行。cloud 网关尚未安装证书。

## 证书已签发，准备修复 IdP 连接

用户回传 cloud.lab.apple1ab.site 单域证书，叶证书链校验 OK，有效至 2027-03-14 05:40:57 UTC。尚未挂载至网关。ra-app 普通查询 curl=6，指定 192.168.1.205 后 TLS 通过但 HTTP 403。控制节点直连 IdP 仍为 200。历史 Caddy 有按源地址限制的 OIDC 专用路由与 403 兜底，实际生效配置需由控制节点核验。

在中央工作树由操作者执行 sudo /usr/bin/python3 -I scripts/operations/nextcloud-idp-link.py --apply。去掉 --apply 可仅预检。脚本要求实际容器 IP 与连接源地址吻合，两个既有专用路由匹配，发现接口无匹配放行且存在 403 兜底。只克隆本 realm 的发现、证书、用户信息及令牌路由，来源限单个 /32。修改前比较 Compose 展开结果并验证 Caddy。备份旧 Compose、保留旧网关版本，切换会重启网关。指定地址确认 200 且 issuer 一致才更新 app 的 extra_hosts 和当前容器 hosts。重测失败尝试回切。无容器重建，不改 NAS、账号、证书或客户端。容器重建导致 IP 变化时应复核并替换旧 /32。正式接入前仍需处理 ra-web 转发协议、云盘证书安装续期、插件与登录验收。

三项测试通过，含模拟网关失败、DNS 失败及成功，Compose 使用真实 docker compose config，未访问生产 Docker。另用历史隔离 Caddy 样本替换域名、监听地址验证渲染，PHP 探针通过语法检查。实机尚未执行。

## IdP 连接现场通过，HTTPS 待执行

操作员回传 ra-app 的 172.30.10.4/32 已获得两条限方法及路径的后端路由。指定地址由 403 变 200，普通解析由 curl 6 变 200，两次 issuer 均匹配，Coder 与 IdP 探针通过。原网关 lab-legacy-retire-20261211T102643Z，Compose 备份为 /opt/research-archive/docker-compose.yml.before-nextcloud-idp-mj41hgsh。容器地址改变后需要复核来源规则。此处只验证发现服务。

控制节点中央工作树执行 sudo /usr/bin/python3 -I scripts/operations/nextcloud-https.py --apply。使用已经签发的独立证书配置安装及续期回调。仅控制节点 192.168.1.205/32 可通过 Caddy 新域名访问，其他来源对该域名返回 403。原路由保持。Nextcloud 通过专用配置文件追加 trusted_domains，只在 cloud 主机上指定 HTTPS，保留其他主机协议。切换前验证 Caddy，重启后检查门户、IdP、容器发现服务、Nextcloud 状态、HTTPS 跳转和登录页及原后端。检查失败尝试回切并移除本次新增配置，证书保留。成功后从固定哈希离线包预装 user_oidc，检查签名，保持禁用。插件失败保留已验过的控制节点 HTTPS。此步不提供普通用户登录，不更改账号和共享数据。正式登录回调须在 provider 配置后按真实授权请求核对。

隔离验证使用 34.0.6，模拟上游传入 HTTP 协议，localhost 保持 HTTP，新域名转向 https://cloud.lab.apple1ab.site/index.php/login 且登录页 200。缓存插件完整性检查通过。测试证书下的访问范围和模拟失败回退、IdP 脚本回归共 5 项通过。实机安装、Caddy 校验及后续续期尚未验证。

## HTTPS 现场通过，准备单人登录

控制节点执行回传确认独立证书安装和续期钩子登记，当前网关 nextcloud-idp-thfwfgcm，前版 nextcloud-idp-mj41hgsh。正常解析 IdP 成功。user_oidc 已预装，签名通过，保持禁用。统筹独立通过 TLS 复测根路径 302 至同域 HTTPS /login，登录页与状态页 200。真实续期、其他设备登录及 NAS 权限尚未验证。

在中央目录用原用户执行 sudo -v && /usr/bin/python3 -I scripts/operations/nextcloud-pilot.py --apply。脚本只对容器内操作调用 sudo docker，Keycloak 使用当前用户已有的集群配置。默认不传 --apply 只检查。现网客户端禁用且无回调，已只读核实完整组路径、R44 账号及两个登录组为空。现有全员外部挂载会在变更前暂停试点，防止旧资料对新成员可见。未处理旧账号清理。

试点启用插件，通过标准输入注入客户端密钥，按实际授权请求验证 S256 和唯一回调，再启用客户端。先验证无组时登录被拒且不建用户，只把 r44qaabf396 加入 lab-students。用两个独立会话验证对应同一 sub 派生 UID 且只有学生组。异常时尝试关闭客户端、撤销本次授权、停用插件并撤下试点配置。保留 provider 元数据与任何已创建资料。普通设备仍不能从新域名登录。

隔离实测在 target/pilot-oidc.P2Tnrsw1 使用临时 CA、回环 Keycloak 26.8.2、Nextcloud 34.0.6、插件 8.13.0 和合成账号。首次发现 config 文件顺序会影响私有 IdP 访问，已修正为后加载，只匹配 cloud 主机的登录和回调路径。无组回调 403、会话 401，入组后两次 303、会话均 200，UID 与组通过。三项独立测试覆盖挂载范围、错误身份源和越权回退。真实账号尚未执行登录试点。

## 首次现场试点退出，补充 404 诊断

外部挂载 1 有两个组规则，未配置个人规则。现场已过初检，在客户端启用前的登录跳转检查退出。原脚本只报告 Login routes missing。经只读核验，Keycloak nextcloud 仍禁用，回调为空，五组均无成员。未确认容器内错误来源。user_oidc 8.13.0 在 provider 不存在及发现请求异常时同样能返回 404。

新版 nextcloud-pilot.py 先访问登录页，从页面或初始状态提取与本次 provider ID 一致的本地入口，保留原有 issuer、回调和 PKCE 检查。遇 404 时分别报告页面分类、插件路由注册、容器中 Nextcloud HTTP 客户端模拟登录路径的发现请求结果及按请求编号匹配的日志分类，不输出原始日志。若试点失败，回读插件禁用状态。沿用上一节命令，需要操作者在控制节点终端运行，勿在聊天中发送原始日志或凭据。

5 项单测通过。回环实例从页面解析 /index.php/apps/user_oidc/login/1，模拟登录路径时 Nextcloud 客户端发现返回 200 且 issuer 匹配，普通路径对本地地址仍限制。历史失败样本按请求编号识别到 local-address-policy 和 discovery-failed。重复登录两次均 303、账号查询 200，身份和学生组一致。以上为隔离结果，不能据此判定现场 404 的根因。

## 现场发现请求 curl 7

用户回传确认 /apps/user_oidc/login/1 已注册，网页和 Nextcloud CLI 均报发现请求 curl 7。local=1、policy=0。现场已回退插件，已只读复核客户端仍禁用、回调为空、五个组没有成员。此前原生 PHP cURL 直连成功时显式禁用了代理，不能据此认定应用也能访问。

本次在隔离 Nextcloud 34.0.6 中分别仅设置不可达的 HTTPS_PROXY 和仅设置 Nextcloud proxy，两次均复现应用 curl 7、原生直连 200，加入限主机和登录路径的例外后应用恢复 200 并匹配 issuer。Nextcloud proxy 场景另做一次登录，回调 303、会话 200、学生组匹配。7 项单测通过。现场是否有这个代理问题待验证。

复用原试点命令。先对照应用和原生直连。仅当应用 curl 7、有代理、允许本地请求且原生 HTTPS 直连 .205 成功并验证 issuer 时，给 cloud 域名的 OIDC login 与 code 请求追加 idp.lab.apple1ab.site 到代理排除列表。保留既有排除项与 TLS 校验。应用发现复查通过才继续，失败尝试撤回两份试点配置并停用插件。没有改动 Docker 全局代理、网关或 NAS。

## 代理对照现场确认与排除列表修正

现场 nc_proxy=1、env_proxy=0，Nextcloud 连接报 curl 7，同一容器原生直连 .205 返回 200 且 issuer 匹配。前版把排除项限定为从 0 连续编号的 PHP 数组，生成配置前就退出。实际类型尚待回读。插件已停用，Keycloak 客户端禁用、回调为空、五组无成员。

用户同意排除 *.apple1ab.site。使用本版 Nextcloud 内置 Guzzle 实测，字面 *.apple1ab.site 不匹配，.apple1ab.site 可匹配 idp.lab 和 cloud.lab 两个子域名，不匹配裸域和相似域名。仅在新域名的 OIDC 登录、回调请求中给 Nextcloud proxyexclude 添加 .apple1ab.site，环境变量仍只补 IdP。按首个空闲索引合并数组，逗号字符串以数据形式转换。使用摘要比对旧值，不打印排除项。登录探测失败仍回退。

8 项单测通过。隔离 Nextcloud 的稀疏数组、命名数组、逗号字符串、null、普通数组分别实测保留旧值和恢复发现请求，回环实例将后缀替换成测试主机 localhost。字符串场景另验登录 303、会话 200。待操作者复用原试点命令，尚未改变现场代理设置。

## R44 现场统一登录试点通过

操作者回传确认原排除列表是四项逗号字符串。仅在登录和回调请求中加入后缀，五项生效，应用发现 200，issuer 匹配。实际回调 https://cloud.lab.apple1ab.site/apps/user_oidc/code，PKCE S256。未分组时回调 403、会话 401；加入学生组后两次回调 303、会话 200，UID 相同、无管理权限。已只读复核客户端启用和唯一回调。请勿重跑首次配置脚本。

统筹在控制节点通过离线 Playwright 和 Chromium 做两次真实浏览器验证。浏览器单独指定三个内网域名解析至 .205，排除了宿主代理环境。先通过 Coder 登录 R44，再进入 Nextcloud provider 1，浏览器完成授权码跳转，无第二次密码提交。Coder ID、Nextcloud 派生 UID、唯一学生组均核对成功。WebDAV PROPFIND 207，第二次使用 --trial-file，在验收账号根目录用随机文件名及 If-None-Match 创建 201，读回 200 内容一致，按 ETag 删除 204。未清空回收站。脚本 scripts/review/r45/cloud-login.cjs 从 target/sso-browser.VJsZ5H3b 运行。

入口仍处于试点。Caddy 配置按 .205/32 放行，本机绑定 .205 和 172.30.10.1 时实测 200，绑定 100.64.0.1 时 403，未验证独立学生设备。公共资料、正式门户入口及多用户开放未验。旧 5 个本地账号和资料未清理。下一步在控制节点终端执行 sudo -v && /usr/bin/python3 -I scripts/operations/nextcloud-legacy-audit.py 只读核对本地管理员、外部挂载及共享文件夹授权范围，脚本已通过模拟数据测试。清理前核对共享归属及应急管理路径。

## 旧账号现场盘点与单设备方案（已替换，未执行）

实机 6 个启用账号，包括一个仅学生组的试点、4 个本地普通成员和唯一的本地管理员。五个本地账号均匹配同一个可写外部挂载，试点不匹配。两个共享文件夹没有直接授予派生学生组。未统计每个账号创建的共享链接及文件所有权，不能据此认定可删除共享数据。

单设备 /32 方案仅做隔离测试，未在现网执行。用户明确要求沿用 Coder 的网络范围，当前命令见下节。

隔离实例 user:disable 和 user:enable 已验证。默认登录插件选项在隔离测试中未达到预期，未用在现网。三项单测通过，含失败回切。用本地 Caddy、回环源地址和模拟上游验证控制端 200、指定端 302 到正确路径、其他端 403。另独立核对现网门户、IdP、OIDC 发起请求和应急表单正常，未重启或变更现场服务。

## 与 Coder 内网及 Tailscale 范围对齐（待执行）

在控制节点中央目录执行：

```sh
sudo /usr/bin/python3 -I scripts/operations/nextcloud-access.py --apply
```

省略 --apply 仅预检。脚本从当前 Caddy 的 Coder /lab/* 反向代理读取来源，检查与 192.168.1.0/24 和 100.64.0.0/10 一致，允许列表中同时出现控制节点 /32。只向 cloud HTTPS 路由复制该列表，保留其他来源 403。新域名默认登录进入现有 Keycloak provider 1。控制节点保留应急表单，其他来源的本地登录 POST 返回 403。旧 8080 入口未改。网络范围不自动同步后续 Coder 配置变更，不授予 Keycloak 成员资格。

复核 6 个账号及挂载基线、验证 Caddy 后停用 4 个旧本地普通账号，保留本地管理员、试点账号及文件。网关重启后核验默认登录、应急表单、容器发现服务及两种来源的状态；失败尝试恢复网关和本次停用的账号。切换前实测本机内网来源 Coder/IdP/cloud 登录页均 200，Tailscale 来源 200/200/403。DNS .205 对三个域名均返回 .205。

4 项测试通过，包括真实 Caddy 回环代理模拟 4 类来源的 16 次请求，检查默认跳转、应急入口、本地登录提交和文件页。实际部署和独立设备通过 Tailscale 的 DNS、路由与登录仍待验收。
