# R7验收：本机中文身份候选已通过，进入用户页面联合验收

## 最新R7H：最后三处阻塞关闭，真实浏览器独立复跑通过

2026-11-16（新加坡）。W2实现`8552513`及报告`3b1bf01`分别导入`1c3cb14`/`1b9febf`；
W4浏览器程序`74c65d3`及报告`d5dc1d3`分别导入`679d683`/`d60c08f`。
统筹未修改worker实现，独立复验下列结果通过。

| 验证 | 实际结果 | target/review-round7/证据 |
| --- | --- | --- |
| 新启动self-check | 原9/9，退出0，含中文页与发布前释放端口 | backend-446b7d75 |
| 独立后端观察 | 12/12，OIDC/UUID/角色/中文配置/端口/正常清理通过，无保底清理 | backend-446b7d75/review.json |
| 浏览器作用域预检 | passed=true，仅假Page运行前检查，未输入真实凭据 | browser-preflight-FlNN8r/review.json |
| 真实浏览器整链复跑 | 新隔离context，原浏览器程序退出0、PASS，四张截图 | browser-independent-2ad454d9/review.json |

真实浏览器使用仍活的`cand-2ab85f2588`，后端source_ref
`85525138ca6ec3f91be933f2ce5e2704cf4ff831`，公开origin`http://127.0.0.1:4302`。
已实际复验中文匿名入口、中文IdP页面、member/admin五位密码OIDC、同fixture UUID、
member非管理员/管理API403、admin管理员/管理API200、中文菜单、刷新与context隔离、
CSRF缺失/错误403、创建201和取消200/CANCELLED、内部404与外部回跳。
密码只填本次IdP，日志不对外输出Cookie/token/CSRF/code/state；复验仅改本次测试账本。

临时自检server在发布ready前shutdown/close/join，W4已能绑定同一公开origin；
新realm国际化及默认zh-CN生效；浏览器函数显式接收校验后的handoff，不再引用main局部变量。
最后三个阻塞已关闭。原生命周期3/3、代理16+12+10+5和A/B/C1/C2结论保留，不重复旧全套。

本次首次独立后端观察`backend-42c0a35b`因观察器未开启地址复用，将已释放端口的TIME_WAIT
误判为占用；实际启动的W4预览已成功监听，观察器等待其退出超时。该次是观察器问题，
临时预览和本次后端均已清理。修正探测后重跑为9/9+12/12，不计作worker回归。

当前候选在2026-11-16 **18:18:31 SGT**自动到期；统筹保留现有W2后端与W4预览供用户
看页面，没有把自检新run替换进去。新增自检环境已自行清理，无本次残留。
浏览器程序SHA256：`f230a11a07ba6857a6bc5403135853f05650a3cb618ee07eadb97ae2d5e1f220`。
协议相对回跳沿用已通过的R6B协议证据，本次浏览器程序实测外部绝对回跳，未另声称
浏览器重复了所有历史负例。

本轮验收通过的范围是**本机真实身份服务→官方Coder→Policy→中文Portal**，
不是整个平台上线。资源/存储/连接未接，资源503、Home未配置均如实显示；实际NAS、
PTY/IDE/SSH、正式TLS、集群/真实库和现网部署仍未验收或执行。
下一步[用户与统筹联合看页面](../coordination/PORTAL-REVIEW-R7.md)，原W2/W4本轮完成，
不再重发R7H；界面意见集中后交原W4，其他worker及已过后台不返工，不新增worker。

## R7F记录（历史，剩余阻塞已关闭）

## R7F：核心修复已验证，三处剩余阻塞

2026-11-16（新加坡）。W2 `6fc345b`已导入`040308c`；W4代码`64e9ed5`与报告`b270ecc`
分别导入`b36d4eb`、`758bc23`。原实现未由统筹代修，仍只本机合成候选。

实际复验：

- W2正常自检原7/7，退出0；独立12项中10项通过，证据
  `target/review-round7/backend-75def696/review.json`。两个实际新OIDC会话的Coder/Lab UUID
  精确等于fixture，member=false/admin=true；无伪https配置，Coder私有文件归入0700 run，
  启动前SIGTERM处理、正常全部进程/数据库回收均成立，统筹无保底清理。
- 独立生命周期3/3，证据`target/review-round7/lifecycle-eb0bbc08/review.json`：
  本次launcher PID/run/子进程身份握手后，coder_ready阶段TERM退出1，短TTL退出0，
  精确杀本次Keycloak后退出1；三次handoff均撤回、子进程及本次库无残留、不需保底清理。
  短TTL的ready后实际耗时约5.8秒（含退出清理）。原lifecycle_test以全局runs/hand off选阶段，
  本次未原样重跑其5项，不把别的run当本次握手；DROP故障未由统筹再次重跑。
- W4相关测试16/16、原正常路由12项、raw HTTP/upgrade/退役10项均过；独立原五项反例
  5/5，证据`target/review-round7/proxy-9DAjPc/review.json`。改代理目标、空userinfo、过期
  漏拒已修，删除/替换handoff的运行期退役成立。此前已建的独立identity dist复用，前端
  应用本轮未改，不重跑无关61项/Go/旧鉴权矩阵，4190及原dist未覆盖。

**进入真实浏览器验收前，现有三处明确阻塞：**

1. W2自检的临时HTTPserver一直占着public_origin直到候选退出。handoff已ready时，统筹
   实际启动W4预览，退出1并报端口被占用（本次54501）。要在发布交接前关闭临时proxy，
   释放公开端口给W4，后台Coder/Policy/IdP继续活；不能只交一份self-check结束即消失的文件。
2. 本次新realm实际internationalizationEnabled=false、defaultLocale为空，未启用中文登录。
   固定包base/login/theme.properties列zh-CN，中文消息资源messages_zh_Hans存在；
   W2配置新realm后由W4实际浏览器核对，不改已有Keycloak。
3. W4浏览器程序login在main之外，直接引用main内的handoff，实际函数运行到IdP处会
   `ReferenceError: handoff is not defined`。最小假Page运行预检已复现，未填任何私有凭据，
   **不是实际浏览器结果**；证据`target/review-round7/browser-preflight-i6LRuq/review.json`。
   首次VM预检漏提供Node URL全局（IZY8ub）是观察器准备问题，补齐后以上结果才用于判定。

当前观察器SHA：W2 launcher
`0e16cb5c37700a5cdbe6b5fa51808a276ca1b01183d1a301fa706619648c6e44`。
W2报告仍夹旧cand-48ceb0b45f/https别名，按当前源码实测接受，不把旧正文当新状态；
下一份应清理历史与提供包含当前源码的新活handoff，真实浏览器不得省略。

仅原W2按`R7H-W2-handoff-locale.md`、原W4按`R7H-W4-browser-finish.md`收尾；
先各修小项，W4真实浏览器等W2活环境，原OIDC/回收/代理与A/B/C1/C2不返工。
R7尚未端到端通过，不新增worker/分支，不改变已选路线。所有本次复验环境已自行清理；
现网、已有Keycloak、4190及root/集群/真实库/网关/NAS/PTY/IDE现场边界不变。

## 首次验收（历史，阻塞已部分关闭）

2026-11-16（新加坡）。用户已选择独立身份服务+官方Coder OIDC，本轮仍是本机隔离候选。
本次已读两方报告、审查源码、导入并实际复验；没有修改worker实现或操作现网。

## 已导入与已通过部分

| 交付 | worker提交 | 统筹导入 |
| --- | --- | --- |
| W2最后的C2模板格式 | 102defd | d68a400 |
| W2候选启动器/报告 | c51a1be | 6a3c2ed |
| W4候选代码 | 754d204 | 0afff05 |
| W4报告 | b90bc25 | 91df6d1 |

W4两个新生成截图及其截图索引追加未导入源码，原图保存在忽略的
`target/review-round7/worker-screenshots/`，不改worker分支。其他代码原样导入，非验收通过。

- C2两份实际生成的模板fmt-check均0，v2在上传前确实执行formatter/check。证据
  `target/review-round7/fmt-vjp2ufmu/review.json`；最后非功能小项关闭，C2整体已验收，
  不重跑已通过的31项、A/B/C1或旧49/19/7。W2报告32项，本次统筹只针对性复验新增格式。
- W2确实启动独立Keycloak、官方Coder、两随机库与实际Go构建的Policy；原自检8/8、退出0。
  实际匿名/无效会话401、旧原生密码会话取得Lab/me与CSRF申请取消成立，不能当OIDC实证。
- W4相关测试14/14、独立identity构建及原路由脚本12项通过；类型检查通过。
  构建输出到独立target，未覆盖原dist或4190。首次路由命令因未指定identity dist被正确拒绝，
  随后指定本次identity产物重跑通过，不算worker路由缺陷。
- W4报告真实浏览器在Incorrect login type处停止，并准确列未执行项，没有伪造成功登录。

## W2：OIDC身份、配置与运行生命周期未成立

独立观察器`scripts/review/r7-identity-backend-review.py`执行原候选self-check，不修改请求
或身份。只临时代理本次官方回调走HTTP协议，**不是新的真实浏览器验收**。
原8/8仍过，独立1/8；证据`target/review-round7/backend-90665c62/review.json`。

1. 本次随机库中member/labadmin都为`login_type=password`；两个真实OIDC流程均回调403，
   后续users/me401，错误确为Incorrect login type。自检拿的是原生密码会话，且
   real-session断言接受200/404、未比对期望UUID，不能证明候选身份已通。
2. `LAB_POLICY_CODER_ACCESS_URL`被伪设成https同端口，而实际公开origin是http。
   身份阶段可以不配置未接入的workspace/应用reader，不能制造一个不存在的TLS入口。
3. Coder helper用自己的A.OUT，配置/日志不在候选run内，其父目录本次实测0775；
   候选run0700不能证明Coder所有私有输出已归入该run。
4. 正常self-check结束确实漏停本次Coder子进程（只登记到A.PROCESSES，候选finally未消费）；
   两库自行删除，但Coder仍活。统筹仅按本次Popen对象terminate/wait清理，未扫旧进程。
5. 源码审查：SIGTERM处理器在全部启动后才安装，TTL仅写expires_at没有执行到期退出，
   未监控Keycloak，后台死亡可返回0。启动期handler确实为默认；本次未额外杀第二组进程
   冒充完整信号/到期实测，需worker补有效生命周期回归。
6. 启动前校验的四个负例（空userinfo、带path、带query、非有限TTL）均走到run目录创建。
   该负例在目录创建处截停、未创建库/进程，证据`target/review-round7/inputs-8wzlngzc/review.json`。
   旧handoff的source_ref=8599f2a并不包含启动器提交，需先提交实际代码再启动、记录正确来源。

固定官方SDK/CreateUserRequest支持`login_type`，服务端OIDC已配置时接受OIDC建号；
也可用已验证的官方convert-login。不得用SQL改login_type或开启自动注册来掩盖错误。

## W4：固定代理目标与运行期退役未成立

`scripts/review/r7-identity-proxy-review.mjs`只启动本次随机端口的模拟Coder/Policy和另一
回环接收端，以`candidate-probe=synthetic`作无效测试Cookie，不触达外部或真实凭据。
原路由正常，新边界1/5，证据`target/review-round7/proxy-6IJjdO/review.json`：

- 正常origin-form请求确实到固定Coder。
- absolute-form和`//host:port/path`请求都能覆盖`new URL(req.url,targetOrigin)`的authority，
  实际命中交接中未登记的回环接收端，各1次，并带上该测试Cookie。HTTP与upgrade路径
  存在相同构造，报告“请求不能决定目标”目前不成立。
- 空userinfo `http://@127.0.0.1:<port>`在WHATWG规范化后被接受。
- 预览启动时校验期限，运行超过expires_at后仍200并继续代理；handoff删除/替换也未观察。

浏览器完整验收继续未完成。当前脚本只覆盖部分原清单，还需补两名真实登录身份、角色
边界、浏览器内CSRF写/取消、外部回跳；完整origin/IdP填密位置及私有fixture也要核验，
不能只比port。失败应立即停止，不能失败后继续打印笼统PASS。

## 后续与边界

仅原W2/W4按`docs/coordination/workers/ROUND7-FIXES.md`修订；可以并行，W4的真实
浏览器链路等W2正确候选就绪后做。C2/A/B/C1及W1/W3不返工，不新worker/分支。
R7后端/代理源码SHA分别为
`9ab0c6e3fbba601ab3c54a30e5cc2284f7fa4cec1dd909e70dddd2aebbe62fa2`与
`3960bfe3314c265f0f11c54b9bd9d8fb8407882c7bd70a426d0f17e63ce4d27b`。
现网/已有Keycloak/4190保持；所有测试残留本次子进程、两库已清理。未执行root、集群写、
真实库/账号、网关/TLS、NAS/PTY/IDE，不将本轮失败反向解释为已选架构不可行。
