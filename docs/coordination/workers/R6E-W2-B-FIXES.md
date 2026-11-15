# 原W2，B批只修三个实际入口缺口

78433ea已通过B批验收，三个入口问题均关闭。当前转入[C1](R6E-W2-C1-migration.md)，
本页仅为历史，不再重做已通过B项。

继续`worker/w2-round6-auth-evidence`，当前`d6588d2`；保全工作树，不新worker/分支。
先读统筹`docs/reports/COORDINATOR-R6E-B.md`。原11项、真实49+独立9保持通过，
A批不返工。本次只修下面三项，不扩到C数据迁移、产品登录或现网配置。

## 1. 每种实际opener都必须逐跳检查

Client.request目前使用`opener or self.opener()`，外部传入普通opener就完全绕过CheckedRedirect。
run_session的初始OIDC及admin/Bob/Erin/legacy仍有这种plain build_opener，属于现有调用路径。
统筹实际向注册A请求，传入带CookieJar的普通opener，A跳到未登记B，B收到1次请求。

统一实际入口使用检查过的opener。对于传入的未经检查opener，可明确拒绝，或安全地构造受控
版本并保留所需CookieJar；不能默默信任，也不能只改默认分支或测试用的opener。
保留逐跳、精确scheme/host/port边界，覆盖初始OIDC的302链及普通API传入opener路径。

## 2. 相对form action必须在真实browser_login中解析

当前action_url只是html.unescape，`action=/submit`会被Origins拒绝而不能提交。
用真实当前页面URL解析相对form action后再检查来源、发送POST；不能使用最初页面或不可信
字符串自行假定base。原测试的`Origins.check(urljoin(...))`并未测试browser_login实现。
回归必须调用实际browser_login：同来源相对action成功且恰有预期POST；恶意绝对/协议相对/
未登记端口action在目标请求前被拒绝。只向自己的loopback测试服务发合成表单，无外部请求。

## 3. 空userinfo也拒绝

`if u.username or u.password`漏掉`http://@已登记主机:端口/`和`http://:@...`。
按userinfo是否存在判断，补已登记host/port下的空与非空userinfo反例，避免测试因端口未登记
而碰巧失败。保留IPv6、默认端口、合法相对URL和Cookie domain/path/Secure策略。

## 验收与交付

补上三项实际入口回归，不以直接调用normalize/check替代网络入口；证明目标服务未收到请求。
参考统筹`scripts/review/r6eb-origin-review.py`（9项中4项失败）；不修改统筹QA来凑通过。
修后跑原origin测试、新反例及一次真实auth5_oidc即可。源码若调整opener接口，提供相应使用方式；
不能为兼容旧工具允许未检查opener。不重复workspace/Go/前端或已关闭A清理全套。

更新原`docs/reports/W2-R6E-B.md`与AUTH5-EVALUATION：精确source_ref、命令、通过/失败、
外部请求数为0、真实/模拟边界。仅提交源码/有效测试/报告，环境与凭据不入Git。
保留A批0700/0600、独立config/cache、kill/wait及真实Ctrl-C处理；不改上游或冻结契约。
root、集群写/server dry-run、真实库/账号/已有Keycloak、宿主socket/NFS/配额、网关/DNS/TLS、
镜像导入/部署切流不做，4190与旧平台保留。统筹继续只指导/合成/验收，实现由你完成。
