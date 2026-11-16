# 门户统一操作体验：可行性与实施建议

用户随后明确要求Coder暂保持现状。本评估暂不实施，优先[R8真实集群试点准备](workers/ROUND8-CLUSTER-PILOT.md)与配额防绕过；不撤销已选IdP/OIDC或既有门户能力。

2026-11-16（新加坡）。用户希望日常使用不再跳到Coder页面，询问功能能否放进实验室门户、
是否可行及实现难度。本文件是结合固定源码与官方资料的评估，未开始新实现/派工，
不将体验需求扩大成移除Coder Server/Agent或复制上游源码的架构决定。

## 建议的结果

用户日常只看到实验室门户：统一登录、资源与权限、工作区创建/启停/日志、终端与工具入口。
Coder官方Server/Agent/CLI继续在后台提供工作区、连接和应用代理，Lab Policy继续决定权限、
配额、Home与实际释放后的退账。用API/协议接自己的界面，符合无上游fork的既有路线。

登录可以由门户直接发起官方OIDC入口、经过中文身份页再返回门户，不需先显示Coder的
Email/GitHub/OpenID Connect选择页；仍由官方回调建立Coder会话，门户不收密码，
不跳过state/nonce/PKCE/CSRF。少一次页面中转不等于移除身份服务或全部HTTP跳转。

## 可行范围和难度判断

下列难度是统筹工程判断，不是官方工期承诺，尚未做新功能PoC。

| 能力 | 门户中的目标 | 判断 |
| --- | --- | --- |
| 登录入口 | 中文“实验室账号登录”，直接进入已选身份链 | 较低，需重验Cookie/失效恢复 |
| 工作区列表、创建、启停、删除、日志 | 在门户操作，后台调用官方API及已有Lab准入/账本 | 中等，不能只做按钮绕过配额链 |
| 门户内网页终端 | 自有终端面板接现有Coder PTY/WebSocket能力 | 中偏高，需授权、重连、尺寸、会话恢复 |
| JupyterLab/浏览器VS Code | 从门户直达实际工具，省掉Coder控制台中转 | 中等；保留门户导航的内嵌方式另验 |
| 桌面VS Code/SSH | 从门户发起官方CLI/插件连接 | 专项验证，当前部分入口仍为官方handoff |
| 完全移除Coder，只抽Agent/终端后台代码 | 自己承担连接控制面、会话、代理和升级 | 高，属于另一个大型重构，不建议试点采用 |

JupyterLab/code-server本身是工作区内的独立应用。可以不经过Coder控制台直接打开；
是否能全部嵌在门户内，要验证各工具的frame/CSP、Cookie、WebSocket和路径/子域兼容。
不能简单把整个Coder控制台放iframe就声称完成，也不能为了内嵌扩大用户应用对门户的权限。
桌面VS Code是桌面程序，目标是门户直接启动连接，不是把桌面程序塞进网页。

## 当前已有基础与实际缺口

- `web/lab-portal/`已具备中文资源、权限、申请、Home及本人workspace列表/连接界面。
- `services/lab-policy/internal/coder/`和`coderaccess/`已有官方会话/UUID、workspace/build/
  参数读取及连接适配；当前terminal是官方页面URL，桌面VS Code/ports部分仍handoff。
- 门户自身的工作区写入生命周期、日志及内嵌终端尚未按此目标交付，需要增量契约，
  不能原地破坏已冻结v1.1/v1.2接口或把后台owner凭据交给浏览器。
- 刚通过的R7只有真实身份/Policy/Portal，未接真实workspace Agent、GPU/NAS或IDE；
  终端与IDE必须在受控真实工作区验证，模拟接口或空workspace不能充当连通证明。

## 建议顺序

先统一登录入口及工作区管理操作；再在一个受控工作区验证门户内终端与IDE直达；
最后决定Jupyter/浏览器VS Code的内嵌体验和桌面客户端交接。先证明终端与应用两处接缝，
再扩大改造，不重写已验收的身份、配额、存储控制逻辑。

后续若实施，仍由原worker开发、统筹指导/验收，用户共同看页面；当前没有新开worker或
发送任务。真实Agent/集群/存储/网关/TLS的准备依旧遵守既有联合验收边界。

## 依据

固定v2.38.7源码：`site/src/pages/TerminalPage/TerminalPage.tsx`、`site/src/api/api.ts`、
`codersdk/workspaceagents.go:IssueReconnectingPTYSignedToken`、
`site/src/pages/LoginPage/OAuthSignInForm.tsx`，均在已有`target/review-round1/coder/`内只读核对。
可看到终端重连ID、短期PTY授权与WebSocket入口，以及官方OIDC回调启动链接。

官方当前网页为较新文档，能力方向已交叉核对，实施仍以固定v2.38.7实测为准：

- [自定义门户与API](https://coder.com/explore/how-coder-works/dashboard-and-api)
- [网页终端架构](https://coder.com/docs/user-guides/workspace-access/web-terminal)
- [Web IDEs](https://coder.com/docs/user-guides/workspace-access/web-ides)
- [模板中的Web IDE配置](https://coder.com/docs/admin/templates/extending-templates/web-ides)
