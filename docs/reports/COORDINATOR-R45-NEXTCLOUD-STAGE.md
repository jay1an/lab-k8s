# R45 Nextcloud 统一登录现场准备

2026-12-14（新加坡时间）。目标是普通用户用现有 Keycloak 账号登录门户、Coder 和 Nextcloud，无需再维护网盘密码。用户允许放弃旧 Nextcloud 账号及其个人资料。无需迁移或按同名匹配。此授权仅覆盖旧 Nextcloud 本地账号和对应个人资料，保留 Keycloak 身份、共享目录、外部存储、备份和工作区盘。

## 已执行

中央 scripts/operations/nextcloud-idp-stage.py 默认只读。首次使用 --stage，在现有 lab-candidate realm 上新增禁用的 nextcloud 机密客户端，回调为空，S256、完整组路径 mapper 已回读。现有客户端表示前后一致。启用用户仍为 4 人。五个新组 lab-students、lab-teachers、lab-library-admins、lab-nextcloud-admins、lab-platform-admins 均无成员。未生成第二套人员账号。门户与 IdP discovery 通过内网地址验证 TLS 并返回 200。

Nextcloud 34.0.6 后端 /status.php 返回 200，维护关闭。内网 cloud.lab.apple1ab.site 指向 192.168.1.205，HTTPS 握手失败。现有证书 SAN 只覆盖 coder、idp 和 *.apps。未变更网关、容器、旧账号或文件。

## 待现场执行

控制节点当前用户缺少 Docker socket 权限。由操作者在终端运行 python3 scripts/operations/nextcloud-inspect.py，脚本调用 sudo docker，按宿主机 8080 端口定位容器，输出挂载目标、账号统计、白名单配置项、应用状态和 IdP 连通性。端口选择已做合成测试，尚未在容器内执行。若 8080 指向代理，需另查实际 PHP 容器。独立 cloud 证书沿用现有签发渠道，私钥不进仓库或聊天。

下一步按 deploy/platform/nextcloud/README.md 核验 HTTPS、实际代理来源及容器 DNS。接入 user_oidc 时以 issuer 和 sub 唯一绑定，禁止按邮箱合并。先确认应急管理通道与挂载边界，隔离旧本地身份，核对实际回调后仅开放一个精确地址。先以 R44 普通成员试验，复测同一账号重复登录、无资格拒绝、Coder 登录不变。完成应急管理和新账号验收后，按旧账号清单清理其本地资料，不递归删除存储目录。NAS 授权和门户入口另验。
