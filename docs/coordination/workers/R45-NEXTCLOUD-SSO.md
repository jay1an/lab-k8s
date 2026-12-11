# R45 · Nextcloud 统一登录与 NAS 公共资料库

从中央 `integration/review-round6-closeout` 对照已归档的 R43 现场结果和 R44 首个 CPU 成员计划。Nextcloud 后端由用户确认是 `http://192.168.1.205:8080`，`/status.php` 实测 200，版本 34.0.6、维护模式关闭。建议入口 `https://cloud.lab.apple1ab.site/`，控制节点的内网 DNS 已解析到 `.205`。当前网关证书只覆盖 Coder、IdP 和 `*.apps.lab.apple1ab.site`，需要为 cloud 增加可独立回退的证书与路由。

## 角色和数据契约

Nextcloud 用现有 Keycloak `lab-candidate` Realm 的独立 OIDC client。学生、教师使用本人实验室账号。用已验证的发行者和 subject 对应身份，用户名与邮箱用于显示及已批准的迁移对照。已有本地账号和文件先清点，以明确对应关系绑定。确认会话中的授权撤回行为时同时覆盖浏览器和已签发的 app 密码或客户端会话。现有 Coder 的用户、issuer 和角色保持其当前配置。

| 群组或身份 | 授权 |
| --- | --- |
| 普通学生、教师 | 浏览和下载公共资料，按本人的授权使用 Nextcloud 个人空间 |
| 资料管理员 | 用自己的账号维护公共资料。可授予符合条件的学生，授予与撤销有记录 |
| Nextcloud 站点管理员 | 管理 Nextcloud 应用、用户和设置，独立授权 |
| 实验室平台管理员 | 管理 Lab Policy 的额度、审批与工作区，独立授权 |
| 本地 `admin` | 独立的应急入口，管理端保管 |

界面可显示管理员标记，服务端以可信群组和已授予的应用内权限判定。映射采用精确白名单，限制 Keycloak 侧的群组维护权限。Nextcloud `user_oidc` 的兼容版本、分组功能以及账号匹配方式以已核验发行版为准。参考 [Nextcloud 用户 OIDC](https://github.com/nextcloud/user_oidc) 和 [Nextcloud 官方应用兼容表](https://apps.nextcloud.com/apps/user_oidc)。

公共目录首批只连接 NAS `192.168.1.201:/nas` 下的 `datasets/`、`models/`，与 Coder 工作区所见的数据一致。可额外选择明确批准的公共文档目录。师生走只读挂载，经过授权的资料管理员走单独的写入路径。NAS 端仅向该服务导出批准子目录，保留后端只读/读写分隔。验收外部存储更新在网页端与工作区的可见性，明确索引刷新方式。镜像先展示批准的环境名称、版本、使用说明及可选的发布归档；Registry 内部目录、构建缓存、备份和个人盘都在发布白名单之外。参考 [Nextcloud 外部存储分组及只读选项](https://docs.nextcloud.com/server/stable/admin_manual/configuration_files/external_storage_configuration_gui.html)。

## 发给 W1 · HTTPS、外部存储和现网保护

沿用 W1 工作树。在 R44 问题修正可并行准备 R45。以现有 34.0.6 实例为对象，先只读识别运行方式、代理、可信域、数据库/文件存储、NAS 可用协议及已有应用。交付公开证书覆盖 cloud 的候选、Caddy 路由、Nextcloud 可信代理与 HTTPS URL 设置、WebDAV 和大文件验收及精确回退。以两个 NAS 子目录和隔离试验文件验证分组只读、管理组读写、缓存刷新，以及备份目录在 Web 和 WebDAV 均不可见。现有 HTTP、数据、配置和生产证书的改动由统筹在批准的窗口执行。报告 `docs/reports/W1-R45.md`。参考 [Nextcloud 反向代理](https://docs.nextcloud.com/server/stable/admin_manual/configuration_server/reverse_proxy_configuration.html)。

## 发给 W2 · Keycloak 登录和管理员委派

沿用 W2 工作树，优先完成 R44 最小开通修订，同时可准备 R45 隔离配置。使用同一 Realm 的独立客户端，输出准确回调、最小 claim、学生/教师和应用独立管理员群组、账号冲突及迁移预案。至少测普通学生、教师、受托学生资料管理员、站点管理员及本地应急 `admin`。验收包括同一实验室账号访问两个应用、未授权组拒绝、旧账号无静默合并、资料管理员写权限可撤回、卸权后的旧会话行为、应用之间的管理员权限独立。保持 Coder 当前角色和 OIDC 客户端，按现有标识完成比对。报告 `docs/reports/W2-R45.md`。

## 发给 W4 · 入口与资料库说明

沿用 W4 工作树，先写中文导航和使用说明样稿，包含「公共资料」「数据集」「模型」「镜像目录」入口、资料管理员标记及写入范围。等 W1 确认 HTTPS 入口、W2 固定实际角色字段，再做真实链接和显示。默认沿用现有门户页面与官方 Nextcloud 界面。通过本地用户权限和链接验证后交 `docs/reports/W4-R45.md`。

## 联验顺序

W1 和 W2 的只读盘点与隔离方案可并行。合流后先测新域名与原实例，再测新 OIDC client、身份冲突和权限变更，最后连接两个明确的 NAS 子目录。W4 确认正式入口后接线。W5 等 R45 固定版本，使用已批准账号和试验文件做浏览器及 WebDAV 的读写/拒绝对照，并核对 Coder 登录、原工作区挂载和管理员角色。现场证书、现有数据迁移、群组授予和 NAS 写入由统筹在联合窗口执行。
