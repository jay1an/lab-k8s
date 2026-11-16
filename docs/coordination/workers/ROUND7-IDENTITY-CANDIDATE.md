# R7：已选定身份路线的本机隔离候选

当前R7F身份/回收及代理/退役已通过，仅按[R7H-W2](R7H-W2-handoff-locale.md)与[R7H-W4](R7H-W4-browser-finish.md)收尾公开网页端口/中文及真实浏览器；下文共同字段/路由/范围保持，不重发已过任务。

2026-11-16，用户已明确选择：**采用独立身份服务 + 官方Coder OIDC，准备隔离候选**。
不再停留在方案评估，也不把这次选择扩大为现场部署/接管已有Keycloak的授权。

只沿用**原W2与原W4**，不新增worker/代理/分支；W1/W3本轮暂无新任务，已通过项目不返工。
W2先准备真实后端，W4可同时完成路由/中文入口工作；真实浏览器联调必须等W2交接文件就绪。
统筹负责指导、接口边界、合成和验收，worker负责实现。4190和全部既有服务保留。
统筹集成起点标记为`coordination-round7-auth-candidate-v1`；供两方查阅共同输入，
不要求把自己的分支reset/rebase到该标记，不丢弃已有改动。

## 首批候选的完成范围

在本机回环启动独立Keycloak、官方Coder、随机Coder/Policy库和实际Lab Policy，配独立中文
Portal入口，让真实浏览器完成用户名/五位密码→OIDC→Coder Cookie→Lab `/me`→中文页面。
以实际Coder UUID识别用户；普通成员/独立Lab管理员资格由Policy决定。

首批只打通真实身份/页面，不新增管理员账户管理公开API，不修改v1.1/v1.2冻结契约。
五位合成账号预置/重置使用本次身份服务的本地管理helper；管理员操作正式UI与跨系统凭据
撤销编排留下一批，不用脚本假装已经交付产品。不能因候选登录成功宣称PTY/IDE/NAS已通过。

生产HTTPS、发布来源检查、禁fixture及连接地址校验保持；本机HTTP候选使用独立、明确标注的
回环评审路径，不为HTTP临时放宽生产构建规则。Portal不能收密码、签发会话或自行实现OIDC。

## 共同交接，避免两方各造配置

W2在其忽略的`target/identity-candidate/<candidate_id>/`写`handoff.json`，目录0700、文件0600。
这不是新公开API，只是本次两个本机进程间的启动输入；字段固定如下，不含凭据：

```json
{
  "schema_version": "lab.identity-candidate.v1",
  "candidate_id": "<本次随机ID>",
  "source_ref": "<W2实际源码commit>",
  "state": "backends_ready",
  "synthetic": true,
  "expires_at": "<UTC RFC3339>",
  "public_origin": "http://127.0.0.1:4290",
  "coder_api_origin": "http://127.0.0.1:<本次端口>",
  "policy_public_origin": "http://127.0.0.1:<本次端口>",
  "idp_issuer": "http://127.0.0.1:<本次端口>/realms/<本次realm>"
}
```

公共origin默认4290，可在创建任何资源前通过显式启动参数更改；被占用就失败，不杀已有进程。
Coder access URL、Keycloak精确redirect URI、Policy allowed origin和W4监听端口必须同值。
`backends_ready`只表示后端就绪，不能冒充浏览器/网关/正式发布已通过。超时或停止后交接文件
必须失效；启动命令可重跑，不依赖一次性已过期进程。

另写私有`browser-fixtures.json`：

```json
{
  "candidate_id": "<同本次ID>",
  "users": [
    {"alias": "member", "username": "<合成用户名>", "password": "<本次五位密码>", "coder_user_id": "<UUID>", "lab_admin": false},
    {"alias": "admin", "username": "<合成用户名>", "password": "<本次五位密码>", "coder_user_id": "<UUID>", "lab_admin": true}
  ]
}
```

此文件仅在本次run的0700目录内、0600，供W4测试程序显式读取，不能出现在Git、URL、
前端bundle、静态目录、截图或报告。只含本次合成账号，不能读取已有平台Secret。

## 同源路由归属

| 路径 | 本机预览转发目标 |
| --- | --- |
| `/lab/`及其SPA/静态资源 | W4实际Portal产物 |
| `/api/v2/lab/platform`及其路径段子路由 | 本次Policy公开listener，保留完整路径 |
| 其余`/api/v2/**`、`/login`、官方原生页面 | 本次官方Coder |
| `/internal`及其路径段子路由 | 明确拒绝，不能回落到任何内部listener |

W4只代理交接文件中的本次回环后端，不能从请求参数/任意Host取目标，不暴露DSN或服务token。
Keycloak使用其本次精确issuer独立端口；不要随意改issuer造成回调链不一致。
真实浏览器按浏览器自身Cookie规则，不移植协议实验的LocalCookiePolicy或伪造Cookie。

## 验收

- 匿名Lab API被拒且页面可转官方登录；完整登录后Coder `/users/me`与Lab `/me`为同UUID，
  深链接安全返回`/lab/`，刷新后身份保持；用户密码不经过Portal/API/日志。
- 两个合成身份/浏览器隔离；成员不能访问管理员操作，Lab管理员不因Coder角色自动产生。
- 实际Cookie写验证CSRF：缺失/错误拒绝，正确值在本次库完成一个安全申请/取消操作。
- 五位新设/重置仍用已验证身份服务策略；未知未预置身份不自动取得Coder/Lab账号。
- 外部/协议相对回跳不离开允许路径；内部路由关闭，过期/畸形交接、后端故障不退回fixture。
- 中文页面清楚区分已接身份与未接资源/存储/连接；缺资源服务就显示未就绪，不伪造GPU/Agent。
- 正常退出、初始化失败、SIGINT只回收本次资源；既有4190与其他平台不变。

产物交接完成后统筹统一联调；未实际运行的浏览器/TLS/功能如实列未执行。
root、集群写/server dry-run、真实数据库/账号迁移、已有Keycloak、DNS/TLS/网关、NFS/配额、
镜像导入及切流仍不做。用户后续联合验收前不启动任何现场操作。
