# 实验室网盘

正式入口是 [Nextcloud](https://cloud.lab.apple1ab.site/)。网关和网盘在 02，内网 DNS 在 01。用户浏览器通过 HTTPS 访问。旧的 [R45 网关试验](R45-legacy-gateway.md)包含过期地址，只供追溯。

- [网盘使用和目录对应关系](../../../docs/STUDENT.md) · [个人文件和凭据](../../../docs/operations/RUNBOOK.md) · [归档收件](paper_archive/) · [论文提交页面](../../coder-candidate/r45/thesis/lab_papers/)
- 统一登录由 [Keycloak](https://www.keycloak.org/docs/latest/server_admin/) 发起退出通知，[Nextcloud 用户登录扩展](https://github.com/nextcloud/user_oidc#backchannel-logout)核对签名和对应会话。学生从门户退出后要完成统一登录页的确认。

## 选择训练材料

[选择页](portal_link/lib/Controller/PickerController.php)依赖已绑定的个人网盘身份。网盘按本人的挂载筛选来源，门户传来的来源列表只能缩小选项。服务端[读取目录](portal_link/lib/Service/ExperimentFolders.php)时再次核对真实挂载，不读取脚本正文。项目可选个人项目或实验盘，公共库只出现在只读数据选择页。没有关联个人网盘身份时，仍可在门户手填已获计算授权的路径。

[新版选择页](portal_link/js/r258/picker.js)允许选择单个脚本、调整项目根目录和选择外部数据。旧标签页继续使用原协议。修改时同步核对[门户接收逻辑](../../../web/lab-portal/src/lib/trainingPicker.ts)和[双标签页测试](../../../scripts/review/local/browser/training-files.cjs)。发布和回退按[网盘扩展的版本顺序](../../../scripts/operations/README.md#网盘扩展的版本顺序)执行。

## 部署与撤回

01 运维账号在仓库根目录执行 `python3 -IBu scripts/operations/cloud_logout.py --check`。工具会核对现场服务位置、两个现有的网络隔离规则、网盘加载的实际配置和登录客户端。`--verify` 使用两个真实验收会话。需要运行浏览器的步骤请先准备好[浏览器依赖](../../../scripts/review/README.md)。

| 操作 | 顺序和预期结果 |
| --- | --- |
| `--apply` | 新增网盘配置和两端的网络规则，用网盘自己的 HTTP 客户端校验登录地址，再只更新 Nextcloud 客户端的通知地址，最后运行浏览器验收。重复执行会复验已有配置 |
| `--rollback` | 停用通知，确认该字段已移除，再移除配套的两条规则和配置文件。回到门户与网盘分别退出。撤回不会恢复已结束的会话 |

首次开通验收失败时，[部署程序](../../../scripts/operations/cloud_sessions/rollout.py)会尝试恢复原配置。如果无法确认身份服务已撤销回调，保留接收端。只处理内容和所有权匹配的对象。对已有完整配置重复验收失败，不自动关闭服务。遇到差异查[值班手册](../../../docs/operations/RUNBOOK.md#门户退出后网盘仍能访问)。

## 通知路径

门户结束 Coder 会话并跳转到统一登录。确认后，Keycloak 向网盘内部地址发送签名的退出通知。两端均固定在 `lab-control-02`。沿用本机内部的 HTTP 服务端口 8080，不经过外部转发。签名验证不提供传输加密。若日后拆到不同主机，迁移前先改用 HTTPS 并检查服务端证书。参见 [OpenID Connect 后台退出规范](https://openid.net/specs/openid-connect-backchannel-1_0.html)。

- [网络规则](../../../scripts/operations/cloud_sessions/network.py)在同一个对端条件内同时要求命名空间和 Pod 标签。它只增加指定工作负载间的 TCP 8080 通路。[Kubernetes 网络策略](https://kubernetes.io/docs/concepts/services-networking/network-policies/)按连接过滤，无法区分 URL。
- [网盘配置](identity/lab-cloud-session.config.php)只在指定内部主机、POST 和精确路径下接受内部主机名及 IdP 发现请求。命名的配置项不会覆盖原有文件服务的代理例外。现有 HTTPS 网关、学生工作区与训练任务的网络策略未改。
- 验收使用专门账号。请勿记录 Cookie、回调参数、令牌、用户身份文件、Keycloak 完整客户端响应。
