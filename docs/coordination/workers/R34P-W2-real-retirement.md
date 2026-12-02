# 原 W2 R34P：补完整实际退役控制流

沿用原会话/分支，接d26ec7a/ae9417b，不新worker。先读中央COORDINATOR-R34M-REVIEW.md和自己的R34M任务。只修本次工具，不动现网/真实账号/Secret，不下载/重跑R6大矩阵，不增加平台删除API或raw SQL退账。

当前6测试主要是plan与源码字符串，实际main路径有以下缺口，必须通过实际入口+假API行为验证：

1. **分阶段推进**：running+COMMITTED+已知旧controller是合法起点。先核实际身份/owner/集合，Coder官方suspend撤会话与正常Policy suspend，然后官方stop。停稳后重新读workload/ledger，确认真实消失及RELEASED，再delete workspace并等delete job完成。不能先要求snapshot已stopped/RELEASED才允许发stop，也不能读一次snapshot就一路删。
2. **真正删账号**：现有main没有Coder suspend/delete-user却写COMPLETE。补两项官方动作与状态核实，再Keycloak精确账户logout/停用/删除；不能假设IdP同步撤销Coder。保留Policy suspended审计墓碑，不删realm/client/其它账号。删workspace使用v2.38.7已验证的POST /workspaces/{id}/builds transition=delete并等job，不靠未验证的DELETE workspace。
3. **正确鉴权**：Policy public PATCH不接受你当前Authorization Bearer方式；serve.go public取Coder-Session-Token/Cookie，Cookie写需CSRF。复用common.browser_for(old_admin(),admin=True)正常Lab管理员；Coder owner维护会话只用于官方Coder管理，不把两身份混同、不升级r8-admin为Coder owner。正常Coder roles=[member]不是管理员，按角色含义及权威platform_admins判断，并精确校验workspace owner。
4. **真正续接**：checkpoint绑定目标/环境/阶段事实，已完成workspace删除后IdP失败的重跑应重查并续后阶段，不再stop已删除对象；中途重试、已删除对象、不一致对象都要明确处理。最后逐项事实满足才COMPLETE。日志/文件不含凭据，不新增人工批准流程，原用户授权仍有效。
5. **来源与TLS**：明确Coder/Policy公开HTTPS origin，Keycloak只lab-idp-candidate/keycloak:8080实际Service来源；拒绝userinfo/任意外部初始URL/未登记端口。API跳转在转发前拒绝，当前urllib会向不同回环端口转发Authorization（中央已复现）。正常OIDC Browser登录保持，不因此重写旧登录流程或关闭证书验证。

复用R34M任务中已给的Secret引用及精确账号/workspace/reservation，不要求worker读真实值。静态snapshot只能作预期/白名单，实际execute重新观察，不把它当授权事实；默认plan仍无写。旧controller残留时仅给统筹精确owner/binding/UID清理计划，不凭labels授权或SQL假释放。

最少跑通实际main+假API：合法当前初态→stop→观测释放→delete build job→两身份系统退役；workspace删除后IdP故障再续接；普通member角色；错误owner/外部初始URL/跨origin redirect未收到凭据。测试不能只mock掉整个coder_stop_delete去证明它内部完整，也不能靠扫描verify=False字符串通过。

中央r34m-retirement-probes.py后5项为本次反例；如入口重构，交等价实际入口测试，不改变其行为期待。与原W1可同时开始，W5后置。交docs/reports/W2-R34P.md/ref及短结果，本地提交不push，无实际退役/自动消息。
