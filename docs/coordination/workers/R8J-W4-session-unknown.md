# 原W4：只修一个未知会话状态误报

沿用worker/w4-round6-joint。读中央COORDINATOR-R8F；统筹已把你ae71ec1与W2的新
2ac1b8a/实际logout.json接上，成员和管理员完整退出、再次输密码等10/10通过。
你的报告仍停在旧4302的时间差已由集成解决，不再派OIDC/退出回跳旧任务。

仅修SignedOutPage的错误/未知状态：一次完整退出后，旧标签保留complete标记；同浏览器
另一标签重新登录，再给旧标签的Lab /me注入503并刷新，旧页显示“已退出登录”，实际
Coder /me200。证据：中央target/review-round8f/browser-independent-CiX1Nb/review.json
及同目录signed-out-api-error-with-active-cookie.png。

非401错误/网络未知不得被marker或返回state覆盖为成功/匿名，应显示无法确认当前状态和
重试入口；已确认401、真正完整回跳、正常刷新结果保持。不要新增认证/绕过CSRF或清除
所有浏览器数据。对Provider.error/sessionExpired等明确区分，完成标记不代替当前验证。
补真实组件正负对照：有效登录、确认401、503/断网和旧marker；用当前公开配置与严格
handoff可重现，不用伪造后端退出参数。

只跑受影响状态/类型及这个新反例，不重跑68项或正常身份十项。交W4-R8J.md；原4320
前端/后端别原地覆盖，修订供统筹另构建。旧4302已到期，4190退役；无root/集群/网关写。
