# 原W4：修退出完成判据与配置/凭据边界，等新后端做真实联调

继续原`worker/w4-round6-joint`；先读中央ROUND8-FIXES与COORDINATOR-R8，不新分支/worker。
保留直达OIDC、中文、退出按钮及原代理/退役边界，仍只改Portal/自己的发布预览，不改上游
Coder或冻结公开API。完整退出依赖W2新候选，不能再用自行补字段的旧handoff宣称通过。

1. 修`/lab/signed-out`：当前有效会话直接访问也显示已退出，两个/me仍200。根据实际
   会话与退出流程状态显示，手输/刷新/后退、IdP确认取消或失败不能冒充完整成功。
   不自动SSO；需要重新登录时给明确主动入口，敏感参数不进入URL/日志/截图。
2. Coder当前会话注销确认后及时失效本地身份/CSRF/账号缓存并通知其他标签，即使后续
   配置/IdP失败也不能留旧敏感视图。阶段错误/重试状态不能随AppShell卸载丢失。
   用实际请求代际/取消机制阻止晚到getMe重建旧身份；保留401/5xx/断网的不同语义，
   不将未知结果当成功。BroadcastChannel用后关闭，不引入令牌本地持久化。
3. 公开配置明确可信issuer/client/endpoint来源与环境：未知HTTPS源与配套endpoint也要
   拒绝，不能只靠“两个URL彼此相等”；原始空userinfo同样拒绝。已存在但非法的runtime
   配置失败关闭，不能静默回退旧构建值。仅无该端点且确有明确静态部署配置时才按声明
   模式加载，身份候选不能回fixture。可为新校验接口传明确的已信任配置锚点，不硬编码
   生产IdP为本机地址；允许适配统筹探针调用，但保留拒绝未知来源的行为要求。
4. 新`identity-logout-failure-check`真正读取并校验handoff/fixtures的权限、schema、过期、
   candidate_id、origin；在每次填密码前确认精确IdP origin/realm授权页。复用已过helper，
   不另开无边界登录函数。断言等待失败时不得吞掉异常后继续报通过。
5. W2给新OIDC-only/退出client及活handoff后，在新的私有run/端口验收：直达中文IdP，
   两角色同UUID；成员退出完成→Coder/Lab401→IdP精确返回→再次主动登录确实输入密码；
   管理员也退出一次；同浏览器多标签失效，另一隔离浏览器账号仍200。退出不停止工作区，
   不suspend、不额外撤销独立API token、不调用IdP管理员全用户logout。直接Coder登录页
   仅OIDC由W2实测配合。
6. 保留缺state/过期的中文新登录恢复，不能重放旧回调/放宽state/CSRF。故障注入明确
   标注；真实退出不得只靠发现页可达或静态“已退出”文字判断。截图避开密码与回调query。

只跑受影响类型/状态/配置/代理检查及上述真实浏览器，不重跑无关68项。中央
`r8-logout-config-probes.cjs`及`r8-auth-browser-review.cjs`提供已复现判据；第一次独立浏览器
因后台页交互超时是不完整run，第二次完整7项是验收依据。自己的测试页可置前/DOM点击，
不要读取用户已有标签页。当前4302到原TTL保持，别覆盖；旧4190已退役不重启。
交`W4-R8F.md`，写真实前后端ref、活candidate/有效期/私有证据和未执行项；无后端时先交
可并行修订，明确等待W2而不伪造。root、集群/网关/TLS及真实账号/库不动。
