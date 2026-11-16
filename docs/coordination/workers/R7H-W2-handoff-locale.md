# 原W2：仅补公开端口交接、中文登录页并保留活候选

本收尾已交付并通过统筹原9/9、独立12/12及真实浏览器复跑，正式关闭。当前进入[用户页面联合验收](../PORTAL-REVIEW-R7.md)，不重复执行下文任务。

继续`worker/w2-round6-auth-evidence`，当前`6fc345b`；保全工作树，不新worker/分支。
中央`docs/reports/COORDINATOR-R7.md`最新R7F复验已接受：真实OIDC两用户/同UUID/正确Lab角色、
无伪https配置、私有输出归属、正常回收及独立启动TERM/短TTL/Keycloak退出三场景。
旧32项、A/B/C1/C2、原大范围R7F任务不返工。统筹只指导/合成/验收。

## 1. 发布handoff前释放自检的公开端口

当前临时`ThreadingHTTPServer`在自检后仍运行到整个候选退出。实际在handoff ready时启动
W4真实identity-preview，立即报端口占用。没有活handoff不是唯一问题：有ready文件仍不能
接管端口。请在OIDC自检完成后shutdown/server_close并join临时线程，确认公开端口释放，
**再发布backends_ready**；Keycloak/Coder/Policy保持运行，交W4独占公开网页端口。
不要SO_REUSEPORT共享，不让W4绕到另一个public origin，不把自检的`/lab/ -> lab`响应当页面。
finally保持幂等完整回收，截止时间/TTL与交接有效期一致。

最小验证是在这次真实candidate仍活时，W4预览能绑定同一个public_origin并返回实际
Portal页面，后端仍健康。可以使用中央已提交的W4预览脚本和独立identity dist；测完预览
只停本次W4进程，别停止保留给后续浏览器的后端。不要只对已退出的self-check测空端口。

## 2. 本次新realm启用简体中文登录

本次实际RealmRepresentation的internationalizationEnabled=false、defaultLocale为空。
请仅对本次新realm配置国际化/支持与默认简体中文locale，保留五位密码等已验证策略；
不改已有realm或上游Coder前端。
固定Keycloak26.8.2本机包的`org.keycloak.keycloak-themes-26.8.2.jar`中，
`theme/base/login/theme.properties`列出`zh-CN`；中文消息文件为`messages_zh_Hans.properties`。
可配置supportedLocales/defaultLocale为包所支持的简体中文，实际表单显示由W4浏览器验收。
不要只写报告说中文或替换Portal文案，身份服务本身的页面要生效。

## 3. 提交后启动并交一份活的环境

先提交本次实际源码，再启动正常保持模式，给**新run的绝对路径**、source_ref、公开origin、
到期时间（新加坡时间及UTC）、launcher PID和停止方法，保留足够时间供W4联调。
报告中的cand-48ceb0b45f、旧4291、https别名等过时正文请移到明确历史或删除，当前结论
只描述最终状态。handoff必须来自包含当前实现的commit，不贴fixtures密码/token。

本次只跑端口交接/中文配置与必要新启动验证，不重跑已通过的OIDC矩阵、三种生命周期、
32项C2或Go/Portal全套。现有lifecycle_test按全局runs/hand off选就绪，后续维护应改成本次
PID/run握手；本轮统筹已用精确归属补做三场景，不因此重派整套测试。
交接后由原W4继续真实浏览器；不自动发消息其他任务。root/现网/已有Keycloak/真实库/
网关/4190和其他现场边界不变。若到期只给可重跑命令，不拿旧run冒充活候选。
