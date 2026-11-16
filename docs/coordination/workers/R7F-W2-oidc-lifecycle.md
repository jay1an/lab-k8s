# 原W2：修R7真实OIDC、身份配置和候选生命周期

本批真实OIDC/回收及代理/退役已通过，当前仅按[R7H-W2](R7H-W2-handoff-locale.md)与[R7H-W4](R7H-W4-browser-finish.md)收尾网页交接和浏览器；下文已过部分不重发。

继续`worker/w2-round6-auth-evidence`，当前`c51a1be`，保全提交/工作树，不新worker/分支。
先读中央`docs/reports/COORDINATOR-R7.md`、`ROUND7-FIXES.md`与原R7共同交接约定。
C2格式和旧证据已全过，不再跑32项/A/B/C1；统筹只指导验收，不代修源码。

## 1. 用户必须真正能OIDC登录

两个候选用户目前都为password。请用固定官方API预建`login_type=oidc`，或已实测官方
convert-login保持原UUID；不得SQL更新login_type，不得开ALLOW_SIGNUPS替代预置。
依据就在固定源码`target/review-round1/coder/codersdk/users.go:CreateUserRequest`的
`UserLoginType json:"login_type"`和`coderd/users.go`对应OIDC分支，配置OIDC后可创建。

自检不再用`/users/login`的ValidPassw0rd会话证明五位/OIDC。实际走本次Keycloak五位密码、
官方回调和新CookieJar，再查Coder users/me与Lab me：都必须200、UUID精确等于fixture，
member不是Lab admin，labadmin才是；404、错误UUID或旧native会话不得通过。
无效/未知身份、来源与CSRF保持；IdP密码不经过Portal，不记录code/state/token/Cookie。
为本次新realm提供中文登录页配置，交W4核验实际显示；不修改已有realm或上游Coder前端。

公开回调端口在W4就绪前没有预览：自检可临时启动只指向本次Coder的回环转发，验证后
释放public端口；或提供W4就绪后执行的独立完整自检命令。backends_ready仍只指后端就绪，
不能冒充真实浏览器通过。发布前的必需健康/身份前提失败就不发布ready，不忽略失败case。

## 2. 去掉不存在的https别名，明确未接入部分

本次public origin为http，不要把Policy的CODER_ACCESS_URL填成不存在的https同端口。
cmd/lab-policy/main.go仅在LAB_POLICY_CODER_ACCESS_URL非空时创建workspace reader；
本批只做身份，可不配置该reader/应用入口，按已有未配置语义返回，不需要放宽生产HTTPS。
从子进程env移除可能继承的这类配置，不能伪造已接连接地址。正式HTTPS规则和公开契约不改。

## 3. 统一本次资源归属，初始化到退出都回收

- Coder当前注册在A.PROCESSES，候选finally未停止它；正常self-check后实测仍活。
  全部本次Keycloak/Coder/Policy采用完整登记与terminate→wait→必要时kill→最终wait，
  包括部分启动、健康等待失败、业务异常、正常、自检、中断。不要扫旧PID或前缀清库。
- 在任何子进程/CREATE前安装受控SIGTERM/SIGINT退出处理，异常进入finally；不能等
  全部启动后才处理TERM。保留原异常，清理失败令实际CLI非零，不能只设flag不验入口。
- TTL要有限正数且≤24小时，使用运行期deadline，到期退役；监控三个子进程（含Keycloak），
  任一意外退出应撤handoff并返回非零，不能当正常结束。handoff删除失败不能吞掉报成功。
- 在调用Coder helper前把OUT/config/cache/log明确放本次0700 run下，日志/JSON0600；
  本次实测A.OUT父目录0775且不在候选run，不能用候选目录权限替其他路径作证。
- 参数前置校验统一精确loopback origin：拒绝任何userinfo（含空@）、path/query/fragment、
  非法端口等；本批可只支持127.0.0.1，不宣称未实现IPv6。所有拒绝在分配资源前发生。

## 4. 来源、交接和验证

原handoff source_ref=8599f2a不包含启动器；先提交实际实现再运行，ref对应本次源码。
关键源码/构建二进制hash可写私有results/报告，不自行增改共同handoff必需字段。
正常run维持可控保留期供W4联调，给绝对路径、启动/停止方法；结束撤ready，不能仅删库
留服务。私有fixtures仅本次0700/0600供测试程序读，报告/前端/URL不含凭据。

针对性测试至少实际正常、启动中TERM、短TTL、子进程意外退出、DROP失败非零、参数拒绝
不分配资源；SIGTERM用ready/阶段握手后发，不用固定sleep或已经结束的子进程凑证据。
实际OIDC两名身份必须验证；本轮不重跑旧鉴权矩阵和无关前端/Go全套。
中央独立观察器`scripts/review/r7-identity-backend-review.py`只是验收用，不要依赖它替你
清理或修身份。更新W2-R7报告，给准确source_ref/结果/未执行，不称端到端已经通过。
root/集群/真实库账号/已有Keycloak/4190/网关等边界按ROUND7保持。
