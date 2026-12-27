# R150–R152 · 退出门户后，同一次登录的网盘也会退出

2026 年 12 月 27 日上午，UTC+8。[R149 的问题记录](COORDINATOR-R149-REVIEW.md) · [部署与撤回](../../deploy/platform/nextcloud/README.md) · [值班检查](../operations/RUNBOOK.md#门户退出后网盘仍能访问)

## 浏览器实际结果

唯一使用的现场身份是专用验收账号。取两个独立登录，每个会话同时打开两个门户标签和网盘。核对门户、Coder 用户编号和 Nextcloud 用户映射后，从第一个浏览器退出并完成 Keycloak 确认。

| 操作 | 门户 | Coder | 网盘 |
| --- | --- | --- | --- |
| 修复前，设备 A 确认退出 | 401 | 401 | **200** |
| 修复后，两台设备登录 | 200 | 200 | 200 |
| 设备 A 确认退出 | 401 | 401 | 401 |
| 此时设备 B 仍可使用 | 200 | 200 | 200 |
| 接着设备 B 确认退出 | 401 | 401 | 401 |

[现场检查](../../scripts/review/live_logout.cjs)还要求同一浏览器的第二个门户标签收起个人信息，再登录时回到密码页面。只验证门户发起、统一登录确认的流程。网盘已显示的内容需刷新或关页。独立会话、离线凭据、工作区和训练不随浏览器退出。

## 变更和问题复现

- 客户端使用 [Keycloak 后台退出](https://www.keycloak.org/docs/latest/server_admin/)和 [Nextcloud 用户登录扩展](https://github.com/nextcloud/user_oidc#backchannel-logout)。只更新一个通知地址，保留原有登录回调、授权方式和角色映射。隔离实测，省略该属性只会保留旧值，显式清空才能撤回。
- 两个服务都固定在 02。后端通过同机集群内 HTTP 8080 传递签名退出通知，不另开外部入口。此段未加密，迁移到不同机器前先改 HTTPS。用户入口与网盘到身份服务的验证仍使用 HTTPS。两端的网络规则和单路径配置见[网盘运维](../../deploy/platform/nextcloud/README.md#通知路径)。
- 首次上线检查触发连接超时，通知尚未启用，已自动移除新配置并复核原状。Nextcloud 递归合并配置，数字键与已有文件服务的代理例外重复。改用独立命名的键，验证两种加载顺序，并从网盘内实测登录服务发现成功。
- 复试时通知生效，配置比较报告差异，程序保留接收端。隔离复现发现，有用户登录后，Keycloak 会向组映射临时写入 `multivalued=true`，更新后该值又消失。[对应源码](https://github.com/keycloak/keycloak/blob/26.8.2/services/src/main/java/org/keycloak/protocol/oidc/mappers/GroupMembershipMapper.java#L93-L94)和[比较逻辑](../../scripts/operations/cloud_sessions/client.py)可对照。只对该类型的 groups 映射归一化这个值。其他映射、显式 false 和角色路径的变化仍会阻止写入。现场 20 次连续读取一致，独立重跑双设备退出通过。
- 共享[运维登录客户端](../../scripts/operations/keycloak_admin.py)按需在内存中加载凭据。建号、网盘和登录页管理无需再先执行历史部署脚本。检查不保存完整客户端对象、登录凭据或用户文件。

## 复查

- 本地执行 `python3 -IBu scripts/review/check.py --only accounts ops docs --nextcloud`。实际启动隔离的 Keycloak、Coder 和 Nextcloud。另有测试覆盖拒绝错误主机、路径与方法，不能覆盖已编辑配置或符号链接，网络规则创建失败、身份更新应答丢失、验收失败与撤回中断。
- 发布前后 23 个相关卷声明和 6 个工作区或网盘相关 Pod 标识、重启情况一致。四卡观测与集群相符。入口 12 项、巡检 62 项、网盘内部连接 2 项通过。约 08:12 的控制面检查有两项留意，近一小时 3 条 etcd 应用延迟，最长 965 ms，另有较早的连接记录。近一小时控制面未重启，无新增连接告警或 API 探针异常。
- 01 上需宿主机权限的论文异常清单回报版本仍未替换。原接收器继续工作。其他发行限制见[当前状态](../STATUS.md)。

## 发布记录

| 组件 | 来源和验收标识 |
| --- | --- |
| 后端组合 | `r139` |
| Policy | `96d22f9c629f`，二进制 `5a7dd72fc814` |
| Runtime | `e9466cb79aad`，二进制 `75ffa372f324` |
| 门户 | `94e4ebea2c86`，`portal-r147-f60d8a02b15d` |
| 账号后台 | `30566b30b9de`，清单摘要 `8431333007bd` |
| 网盘扩展 | `lab_exchange_dav` `a4c2235a647b`、`lab_papers` `29959482088a`、`portal_link` `a4c2235a647b` |
| 实验盘文件服务 | `94216205f9b5`，二进制 `0514f62e2a67` |
| 独立项目文件服务 | `d03b6bb0917d`，二进制 `15d8fd23d8d8` |
| 显卡遥测 | 采集 `84c521e118ef`，二进制 `662c44047b12`，读取 `8b15a64a5bda`，二进制 `33cec9d2b533` |
| 镜像目录 | `workspace-images-225acd3b3aed` |
| 工作区模板 `lab-cpu-small` | `0f93e79f-b9d1-455a-9f6e-aa674db73886` |
| 工作区模板 `lab-gpu-t4` | `74e6c352-b3ba-4f45-8ea1-78ad86f27073` |
