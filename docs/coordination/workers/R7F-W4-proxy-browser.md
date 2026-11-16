# 原W4：修R7固定代理目标、退役，再完成真实浏览器

本批真实OIDC/回收及代理/退役已通过，当前仅按[R7H-W2](R7H-W2-handoff-locale.md)与[R7H-W4](R7H-W4-browser-finish.md)收尾网页交接和浏览器；下文已过部分不重发。

继续`worker/w4-round6-joint`，当前代码`754d204`、报告`b90bc25`，保全工作树，不新worker/分支。
先读中央`docs/reports/COORDINATOR-R7.md`、`ROUND7-FIXES.md`及原共同handoff/路由约定。
中文匿名入口、14项现有测试与12项路由已复现通过；真实浏览器受阻报告保留，不伪造成功。
统筹只指导/合成/验收，实现由你完成。

## 1. HTTP和upgrade都必须使用固定上游

当前`new URL(req.url,targetOrigin)`允许req.url覆盖origin。统筹用本次未登记的回环接收端
实测absolute-form、`//host:port/path`各命中1次且带测试Cookie，原12项不覆盖这个入口。

在实际请求入口拒绝absolute-form、协议相对、可改变authority的反斜线/畸形请求；只允许
受控origin-form path/query。路由和上游请求使用同一次校验结果，hostname/port永远来自
已校验handoff的固定Coder或Policy，不能从请求Host、参数或绝对URL推导。不要只修测试。
HTTP与WebSocket upgrade共用限制，解析失败返回4xx/关闭，不让畸形Host/URL崩整个服务。
正常最长路径段、Cookie/CSRF/响应头和失败502不回fixture保持，内部listener仍不接。

handoff URL拒绝空userinfo：WHATWG会把`http://@127.0.0.1:port`规范化成无用户名，
不能只判断url.username/password。保留现有精确来源、路径和模式/文件权限校验。

补对真实预览发送raw HTTP请求的反例，验证未登记接收端命中0，测试Cookie未被发送；
同类upgrade入口也覆盖。仅使用自己的随机回环端口和合成标记，不访问外部/真实凭据。

## 2. 交接运行期到期/消失/替换时停止使用

当前只启动时校验，实测超过expires_at仍200转发。CLI应保留本次handoff来源并观察有效期、
删除/失效/被替换为其他candidate，及时停止或拒绝代理；不能拿缓存对象无限继续。
有效期短的启动测试应在到期后验证不再访问上游；handoff删除/替换/改坏同样验证。
不得因此读browser-fixtures或暴露它，health状态也不能继续表示后端就绪。

## 3. W2修好后完成原有浏览器清单

可以先并行修代理/生命周期。真实联调等W2新的、包含修订源码commit的handoff，不能
继续用8599f2a旧run。五位密码只填到本次真实IdP页面，不能用native会话/fake-cookie绕过。

- 浏览器程序复用严格handoff校验，私有fixtures检查0700/0600与candidate_id；IDENTITY_BASE
  比较完整origin，不能只比较port。填密码前验证实际页面origin/realm为本次idp_issuer。
  核验本次IdP登录页的中文配置，不能只中文Portal截图而漏掉用户实际登录交接。
- 两个独立浏览器context实际登录member和admin，Coder users/me与Lab me状态200、同fixture
  UUID；刷新保持，身份隔离，Lab管理员标记/菜单/后台权限确实独立于Coder角色。
- 浏览器内缺失/错误CSRF均拒绝；正确CSRF在本次Policy库完成安全申请→取消并核对状态。
  当前脚本仅检查csrf非空，不能当这项已做。不要打印csrf/code/state/password/token。
- 安全深链接回跳及外部/协议相对回跳不离开允许路径，internal不可达、后端失败不回fixture。
  失败立即终止并非零，不在前面fail后继续输出笼统PASS。还没跑到的项目仍列未执行。

所有新截图/结果放忽略target，不再提交生成png；原两图已由统筹保存在target证据，旧报告
可保留历史指向，更新本次实际截图位置即可。真实后端缺资源/存储/连接如实显示未就绪，
入口fixture不能冒称真实身份已通，也不要长期占用4290；临时测试随机端口并清理。

交W4-R7更新报告、source/candidate/backend ref、真实断言与截图及停止方法。只跑受影响
路由/解析/退役/浏览器及必要类型构建，不重跑无关59项或旧C2/后端鉴权矩阵。
独立反例脚本在中央`scripts/review/r7-identity-proxy-review.mjs`，它不替你实现修复。
root/现网/已有Keycloak/真实库/系统证书/网关/4190等边界保持；缺真实浏览器就准确报告环境。
