# 原W2，B批：只修实验客户端的来源、跳转和Cookie边界

d6588d2已复验，当前按[B批修订](R6E-W2-B-FIXES.md)只关闭三个实际入口问题；
本页保留为B批原要求，不重做已通过部分，不返工A。

继续现分支`worker/w2-round6-auth-evidence`，当前`14cfcb7`，保全工作树，不新worker/分支。
先读统筹`docs/reports/COORDINATOR-R6E-A.md`最新验收：E1四凭据矩阵与E6清理均已通过，
本批不返工它们；C批有数据迁移/剩余写对照仍待后续。统筹只指导/合成/验收，实现由你完成。

## 当前明确缺口

`auth5_oidc.py:guard`只看hostname，允许任意loopback端口和file scheme；
`http()`只检查初始URL，urllib隐式redirect没有逐跳检查；`browser_login`仍把整个CookieJar
手拼到表单action。之前的真实登录与安全回跳基础流程已经通过，本次补客户端约束。
这仍是独立HTTP协议实验，不是实际浏览器/TLS/生产登录接线；不实现另一个身份系统或改上游。

## B1. 明确且最小的来源集合

每次运行只登记本次Coder和Keycloak的准确origin（scheme、host、port），
显式处理IPv6/默认端口/相对URL，拒绝用户信息、无效URL、其他端口/主机、file/data/ftp等scheme。
可以保留仅用于本机实验的HTTP，不扩大到任意loopback服务。重启同端口保留原批准来源。
初始请求、HTML form action（先按当前页解析相对地址）、每次HTTP redirect都在发请求前检查。
使用专用opener/redirect handler，不靠只检查最终URL、全局猴子补丁或页面字符串证明约束。
HTTPError返回的最终URL应取异常实际URL，不能用起始form action冒充最终回调地址。

## B2. Cookie交给正确的Jar策略

删除“把Jar里所有Cookie拼成一个Header”的调试路径，保留Cookie域/路径/安全标志的约束。
若Keycloak本地HTTP restart cookie需要实验适配，明确说明触发条件，仅限本次已登记的HTTP
来源与必要cookie，不全局关闭Cookie安全检查；不能绕过OAuth state/nonce/issuer/email_verified。
日志与报告不写code/state/Cookie/token/密码/私钥，保留A批0700/0600和独立config/cache。

## B3. 负例要证明请求没发出去，正例继续跑真实协议

表驱动测试至少覆盖：外部初始URL、未登记loopback端口、file scheme、恶意form action、
外部/协议相对redirect、跨来源多跳redirect；拒绝发生在transport调用前，记录请求次数。
不实际向evil.example等外部目的地请求/发送凭据，可用不联网的记录transport/合成响应测拒绝。
再跑真实Keycloak/Coder正例：已绑定账号同UUID、正常`/lab/`回跳、原外部回跳归一本地，
signup=false下未知身份不建号。不能用已停用/密码错误账号当回跳安全正例。
E1本批源码语义不应改变；客户端修改会影响整个登录链，完成后跑一次原鉴权实验即可，
除非失败或又改代码，不反复重跑workspace/Go/前端或已关闭的清理全套。

## 交付与边界

交源码/有效测试、`docs/reports/W2-R6E-B.md`和更新后的AUTH5-EVALUATION当前结论。
写准确source_ref、完整命令、逐项通过/失败和实际网络/模拟边界，不提交运行环境/凭据。
可参考统筹旧`r6d-auth-review.py --guard-only`三个纯函数反例，但不要改统筹QA来凑通过；
若新接口需要先登记origin，给对应初始化方式和等价测试，不能为迎合旧接口扭曲设计。
继续使用现成固定Coder/Keycloak/JDK和自己的随机PG库，无需下载新工具或集群模板。
root、集群写/server dry-run、真实库/账号/已有Keycloak、NFS/配额、宿主socket、网关/DNS/TLS、
镜像导入和部署切流不做；4190和旧平台保留。B批完成也不代表C批或现网验收通过。
