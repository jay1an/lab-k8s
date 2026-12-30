# 统一建号服务

[管理员日常操作](../../../docs/operations/RUNBOOK.md) · [R78 验收](../../../docs/reports/COORDINATOR-R78-REVIEW.md) · [本地验证](../../review/README.md)

日常建号、补录姓名和重置密码在[用户与额度](https://coder.lab.apple1ab.site/lab/admin/users)完成。以下脚本供维护服务使用。已上线的集群只做核查，不重复切换。

## 核查

在 01 的项目根目录使用原运维账号。普通巡检读取工作负载的公开设置，不登录成员。后三条命令需要原有运维资料与授权验收身份，会触发登录和会话记录，不提交新账号。

```bash
python3 -IBu scripts/operations/labctl.py doctor
python3 -IBu scripts/operations/r77/directory.py verify
python3 -IBu scripts/operations/r71/backend.py verify
python3 -IBu scripts/operations/r71/portal.py verify
```

| 表现 | 先核对 |
| --- | --- |
| 缺少“新建账号” | 实际登录者须为有效平台管理员。检查门户版本、Policy 的[当前版本](../../../docs/STATUS.md)和成员列表接口。老师或 Coder 组织管理员不自动获得此权限 |
| 新账号正常登录但仍显示“待进入门户” | 首次进入中文门户，确认 `GET /api/v2/lab/platform/me` 成功。仅登录网盘不会触发个人计算盘的开通 |
| 创建中断或未收到确认 | 原窗口点“重试创建”。若已关闭，刷新列表，使用原登记项继续创建。已启用的账号不会在重试时重新设密码。若无法确认初始密码，核实本人后用“重置密码”处理 |
| 关联或重置报告身份变化 | 复核登记状态、统一登录身份、原始组、Coder UUID、成员状态与管理员权限。不要凭相同短名接管旧账号 |
| 统一登录可用但建号不可用 | 分别核查专用客户端授权、Policy 的只读挂载、组标识、两个服务间访问规则和 Coder 只读权限。不要导出完整身份记录或密钥 |
| 无法核对名单 | 当前专项核查假设登录域成员少于 1,000 人且 Coder 名单可一次完整读取。超出时先补充分页，再做切换 |

## 服务如何协作

- [接口](../../../services/lab-policy/internal/httpapi/members.go)提供 `GET /api/v2/lab/platform/admin/members`、同路径的 `POST` 和相对路径 `POST /{request_id}/password`。重置只受理经该入口开通且身份一致的普通成员。旧账号没有门户建号记录，继续由原统一登录管理流程维护。
- [建号事务](../../../services/lab-policy/internal/store/registration.go)按短用户名互斥，在创建禁用身份前保存请求编号与独立的随机关联值。核实登录域 ID、归属和唯一组后才设置临时密码并启用。重试核实上次的实际结果。密码只交给统一登录服务，建号表及审计均不保存密码或密码摘要。不得启用请求体日志。
- [统一登录](login.py)隐藏内部邮箱字段。Coder 需要内部关联地址，系统使用随机值和不可投递的 `users.coder.invalid` 域。用户无需提供邮箱。实验室未配置发信服务，关闭邮件找回，登录错误直接引导联系管理员。初始密码和管理员重置的密码均需在登录时修改。Coder 开启 `--oidc-allow-signups=true`，允许此实验室登录域的有效身份首次建档。Keycloak 自行注册关闭，Coder 密码登录关闭。新增身份来源、改登录域或引入外部身份前，先复查[准入条件](admission.py)。
- [首次关联](../../../services/lab-policy/internal/store/registration_link.go)用服务端核实的 OIDC 身份、随机关联值、短名和不可变 UUID 完成。首次进入门户时复核登录域身份和师生组。门户身份、关联、审计和适用的建盘任务一起提交，失败时一起撤回。已有绑定的账号无需逐次查询登录域。原批准人已离岗、账号已有配置或开通暂停时保留登录，交由管理员核实。检查审计中的 `member.create`、`member.link`、`member.password.request` 和 `member.password.reset`，只有请求记录时不能认定已完成。
- [专用客户端](authority.py)使用登录域内的 `realm-management/manage-users` 权限。这是域级用户管理权限，业务操作范围由 Policy 再限制。关闭交互登录与完整作用域，不授予平台管理员、身份模拟或登录域配置权限。集群专用 Secret 仅[只读挂载](mounts.py)到 Policy 主容器。保留原 Coder 只读令牌，不增加 Coder 写令牌。不向业务容器分发登录域超级管理员凭据。

## 普通成员的姓名

[更新姓名](../../../services/lab-policy/internal/httpapi/member_name.go)使用 `POST /admin/members/{request_id}/display-name`。账号从门户创建且仍可用时，管理员可在首次登录前或之后补录。登录名、原始登记与账号对应关系保持不变。已停用或正在办理毕业、已升为管理员、师生组或登录身份有变化时停止更新。网盘从下次统一登录开始读取新姓名。已送审的论文沿用送审时的记录，草稿送审时会重新核对姓名。

- 每次更新前检查登记版本与统一登录的现值。先在 Policy 记下待确认的姓名，再仅修改统一登录的姓名字段。回读核实后才发布姓名和下一版本。
- 超时或回读失败时，管理员点“继续更新姓名”重试原内容。另一个版本或不同的待确认值会被拒绝。登录域中人工修改过的成员先核实归属，不能通过旧表单覆盖。
- 在审计页筛选“更新姓名”。申请和最终结果分别记录，内部快照只保存版本号，公开列表不返回快照。原登记姓名保留用于识别旧的建号请求。
- 迁移 `0043` 不改历史姓名。如果有已更新或待确认的姓名，保留这一代或兼容的账号服务，回退页面前先处理尚待确认的请求。禁止清除登记或手工改版本号。

## R79 学生权限

选择[自定义资源模板](../../../docs/operations/RUNBOOK.md#资源模板和积分)时，登记模板编号和版本。后续登录使用当时确认的配置。新建学生的 GPU、实验盘、项目目录和导师随请求登记。调整权限与毕业停用由[学生权限服务](../r79/README.md)处理。当前有已毕业学生记录，以下 R77 和 R78 的发布步骤只供历史核对。不要将现网直接降级到早期的成员服务。

## R77 与 R78 之间切换

[版本表](../r71/versions.py)中的 `members` 对应 R77，`members-v2` 对应 R78。两者共用同一数据库结构、登录配置和工作区控制器。已有 R77 时无需重新初始化登录服务。

1. 先执行上面的登录核查，确认近期备份。依次运行 `r71/backend.py` 的 `check members-v2`、`stage members-v2`、`release members-v2` 和 `verify members-v2`。后两步还会核对管理员在本人、列表和详情中的标记。
2. 使用 `r71/portal.py` 依次执行 `build`、`check`、`release` 和 `verify`。仅需暂停工作区网页访问时，后端目标为 `members-v2-web-off`，保留建号能力。
3. 回退前暂停办理新账号，核对未完成的登记。先用 `r71/portal.py check-rollback` 验证旧版资源，必要时 `rollback`。若需回退后端，按第一步顺序将目标改成 `members`。不要执行登录域回退。回退期间巡检会报告版本不同，需对照所选版本核实。

## 首次从 R76 部署或退回 R76

从 R76 的 `personal` 状态出发，沿用[固定版本](../r71/versions.py)。先核对最近备份，在无训练和工作区构建切换的窗口逐步操作。每步成功后再进入下一步。不要并发运行不同组件的切换。

1. `r77/directory.py check` 核对现有登录来源、账号和运行工作区，再用 `stage` 准备专用客户端、只读凭据和两侧网络规则。`target/r77-operator/login.json` 仅保存原有显示权限、翻译和邮件找回开关，保留供回退。脚本路径均相对 `scripts/operations/`。
2. `r71/backend.py check members` 和 `stage members` 验证候选程序。`r77/directory.py enable` 更新登录显示及首次建档开关。首次切换时 Coder 会短暂重启，脚本核对既有成员、验收登录、构建和运行中工作区。如开关已启用，重复执行只对齐登录设置。接着运行 `r77/directory.py verify`。
3. `r71/backend.py release members` 发布 Policy，自动执行增量迁移 0038。核对 `verify members`。再按上节完成 R78 后端与门户的发布。
4. 回退前暂停办理新账号并检查“新账号”列表。先按上节退至 R77。要退至 R76，需要用 R77 发布记录回退门户到 R76。退回 Policy 前处理完创建中或尚未关联的账号，再按 `check personal`、`stage personal`、`release personal`、`verify personal` 顺序执行 `r71/backend.py`。切换前会复核未完成的关联，不删表、账号、配额或个人盘。
5. 确需关闭 Coder 首次建档时，最后用 `r77/directory.py rollback`。要求原登录快照存在、后端已经回退且启用的登录身份均已匹配。核对通过后还原显示权限、翻译及邮件找回开关。此操作保留暂存的专用客户端、Secret 和网络规则供核查，旧 Policy 不挂载专用凭据。永久停用需单独安排回收。
