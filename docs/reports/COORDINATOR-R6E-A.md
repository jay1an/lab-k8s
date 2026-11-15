# R6E-A验收（持续更新）

## 最新：A批通过，E1/E6关闭，进入B批

2026-11-15 UTC。原W2提交`14cfcb7`已导入`15a3556`，仅清理实现、测试与报告变化。
本轮E6通过，连同此前已通过的E1，**A批本机验收完成**；不是部署批准或R6E全部完成。

统筹新增`scripts/review/r6e6-cleanup-review.py`，执行原worker 7项清理测试并独立观察真实子进程：

```sh
python3 scripts/review/r6e6-cleanup-review.py
```

- 原7/7通过，含terminate→wait→kill→wait、只kill不wait的反例拒绝、私有config/cache、
  DROP失败报告、真实握手/中断和正常结束。
- 独立4/4通过：发SIGINT之前父进程仍活着、就绪记录属于该父进程、Coder/Keycloak进程均活着、
  本次库确实存在；信号后退出-2、记录中的两个服务进程已退出、该库已删除；正常退出0时
  记录的服务进程/库也无残留；实际输出700、日志/结果600、config/cache目录700。
- 独立测试只用bootstrap指定了这次私有输出路径，没有注入config/cache参数，也没有替被测
  代码做清理。源码中的`--global-config`和CODER_CACHE_DIRECTORY确实生效，kill后wait已写回。
- 四凭据矩阵业务未改，E1接受结论保留；cleanup套件中正常运行了真实完整鉴权脚本，exit0，
  不另重跑相同矩阵/Go/Portal/workspace套件。

证据`target/review-round6-auth-finish/e6-cc344952/review.json`：worker_exit=0、
worker_passed=7、worker_failed=0、4项独立观察全过、coordinator_supplied_cleanup=false。
握手时已确定本次随机库与进程归属，不按prefix扫删，不触碰其他worker历史实验。
正常结束观察只核对握手记录的服务PID，不将其扩大成任意宿主进程清理证明。
补充反例检查`r6ea-cleanup-claims.py`现为3/3通过：kill后确有wait、已退出子进程被握手测试拒绝、
DROP失败影响main退出码。证据`cleanup-claims-61e1706c/review.json`，不启动真实服务。

原报告有“7/7与命令旁旧4/4、重复标题”的文字遗留，按实际7项结果验收，
不因此阻止A批关闭；可在B报告更新时顺手修正文案，不增加产品任务。

下一步只由原W2按`docs/coordination/workers/R6E-W2-B-origins.md`补客户端来源/跳转/Cookie约束。
E2的基础signup=false证据、E3正常回跳证据保留；C批有数据迁移/E4余项尚未完成。
不新增worker或分支，W1/W3/W4不返工；root/集群写/真实库/已有Keycloak/网关/NFS/配额/
镜像导入与部署切流未执行，4190保留。

## 上次记录（f8d7267，历史）

## 最新：E1已通过，只留E6回收/中断/独立配置证据

2026-11-15 UTC。原W2提交`f8d7267`，报告W2-R6E-A.md已核对。
本次接受正确POST IdP logout以及六行四凭据矩阵，不再返工E1。

统筹在真实回环Keycloak/Coder/随机PG上复跑提交源码，**没有使用纠正注销接口的诊断开关**：
原49/49、独立9/9通过，退出0；六行动作前后A Cookie/A token/B Cookie/B token均核对状态与
各自UUID，动作HTTP实际204/204/204/200/200/204。B API token对照确实已创建并保持有效。
证据`target/review-round6-auth-finish/auth5-e5d37062/review.json`。四个自有库均由包装器保底收净，
这不能替代被测实现的独立清理证据。

原输出run-d468f1a2实测目录0700、coderd/keycloak/results文件0600，通过；
cleanup_databases的DROP错误能够被记录，main即使run_session原本返回0也改为1，独立验证通过。
CREATE成功后才登记的源码修订也已接受。workspace源码没有变化，不重复原30项/Go/Portal测试。

E6仍未整体通过，存在两个可重复的测试假阳性和一处报告/源码不一致：

| 检查 | 实际证据 |
| --- | --- |
| kill后wait | helper仍在首次wait超时后仅kill；worker假进程测试只要求waits>=1，把kill前超时的wait也计入，通过错误实现 |
| 运行中Ctrl-C | worker固定sleep30且未先确认进程活着；替换为已经结束、returncode=0的子进程，测试仍判通过，不能证明真中断发生 |
| 独立配置/cache | start_coderd未设置相关argv/env，报告中的独立路径来自统筹包装器；worker自身实现未完成 |

独立反例检查`scripts/review/r6ea-cleanup-claims.py`（无真实子进程/数据库请求）结果：
kill等待顺序失败、已退出进程被Ctrl-C测试错误接收、DROP失败影响main退出码通过；总体退出1。
证据`target/review-round6-auth-finish/cleanup-claims-bbfeaa9a/review.json`。
旧`r6d-auth-review.py --startup-only --startup-kill-path`也仍退出1。
主流程确有外层PROCESSES清理，**未据此断言所有main调用一定泄漏**；可以用main级证据证明
外层回收，而不是强迫helper实现特定结构。但现有test_forced_kill根本没执行外层，不能称已证明。
同理，没有断言worker的那一次Ctrl-C一定未送达，只确认该测试接受已经退出的反例，证据不足。

继续原W2，下一次唯一任务`docs/coordination/workers/R6E-W2-E6-only.md`，只关闭E6。
E1/输出权限/DROP失败结果已过不重做，B/C保持待办，不新增worker或分支。
本次不因报告的4/4或整体退出0直接批准部署；root/现场/已有Keycloak/网关/真实库与4190均未变。

## 前次记录（4247ece，历史）

2026-11-15 UTC。原W2提交`4247ece`，继续`worker/w2-round6-auth-evidence`。
报告实际仍写入W2-R6E.md，统筹已读取；不因文件名不同否定有效证据。
只涉及独立实验/报告，没有Go/Portal或现网部署变更，不重跑其他worker已经通过的检查。

## 本次实际通过的基础流程

- 提交版auth实验47/47、workspace实验30/30均已复现，两个worker程序返回0。
  这只是已写断言的结果，不能替代独立检查或证明R6E全部完成。
- 同一随机库关闭signups后，绑定Bob仍以原UUID登录；允许域内未知身份登录流403、
  `/users/me`401、用户行数不变；已接收E2的这组基础证据，不再重复派它。
- 启用账号完成认证后，`/lab/`正常回跳、外部与协议相对回跳留在本地；E3功能流程成立，
  但URL客户端限制还未通过（见后文），不能升级为浏览器/TLS或生产安全证明。
- 旧空email合成行映射到保留域、恢复约束后可用旧五位密码，再转OIDC保持UUID；这是E5
  基础元数据证明。该用户无workspace，Home在email映射后才插入，因此有数据迁移仍待C批。
- E4原30项通过，包含固定官方版本的500+rbac错误分支；不能据此关闭仍未写的start/改规格/
  用户模板更新、逐项同目标all对照和带数据转换等旧待办，也不能把任意500算授权拒绝。

## A批的关键假阳性：IdP注销实际404

统筹QA `scripts/review/r6d-auth-review.py --matrix-probes`在实际Keycloak/Coder上逐行检查：
动作成功码、同一A的Cookie/API token前后ID、B Cookie前后ID，全部独立读取。

| 动作 | 原提交动作HTTP | A Cookie后 | A token后 | B Cookie后 |
| --- | --- | --- | --- | --- |
| IdP改密 | 204 | 200 | 200 | 200 |
| IdP停用 | 204 | 200 | 200 | 200 |
| IdP会话注销 | **404** | 200 | 200 | 200 |
| Coder logout | 200 | 401 | 200 | 200 |
| Coder suspend | 200 | 401 | 401 | 200 |
| 删除A API key | 204 | 200 | 401 | 200 |

原请求是`DELETE /admin/realms/<realm>/users/<id>/sessions`，没有成功注销。
`observe()`只断言A Cookie，忽略记录的A token/B Cookie与动作状态；suspend用例也只断言
管理API200。因此原47/47不能证明完整六行。B API token对照尚未创建，未声称它通过。

独立诊断只将本次发出的IdP注销改为`POST .../users/<id>/logout`，不编辑worker源文件：
真实返回204，六行动作及前后身份检查全部成立；重置/停用/正确IdP注销均不自动撤销Coder，
Coder logout令被测Cookie401、被测API token仍200，suspend令A Cookie/token均401，删除key只撤目标token。
解除suspend后、删除key之前也实际确认A token仍200，排除了“本来已失效”的假阳性。
这证明了待写回的正确流程，不是原提交已经修好。正式运营的停用/全局撤销需显式Coder处置。

## 清理与URL保护的独立检查

- 普通启动检查异常→terminate/wait的helper故障注入**已通过**。
- 首次wait超时→kill分支**失败**：kill后缺wait；正常分支通过不能替代这个分支。
- 原输出目录`run-7a7582a0`为0775、results.json为0664，尚未达到0700/0600；
  worker也未交真实Ctrl-C残留及DROP失败验证。统筹包装器自己的保护/清理不算worker实现。
- `CREATE DATABASE`实际上已经在main的try内，不能按报告所称的“DB异常前Keycloak没保护”
  去修不存在的同一路径；应检查真实启动/中断/kill/wait/创建成功登记及清理失败结果。
- 纯函数调用guard、不发任何网络请求：外部主机拒绝通过，未登记的loopback端口和file scheme
  仍被接受；仅检查hostname也无法控制urllib隐式跳转。E3客户端来源限制留B批，不在A扩任务。

## 证据与后续

| 证据 | 结果 |
| --- | --- |
| `auth5-dc72c1c6/review.json` | 原47/47；有效矩阵5/6，IdP注销404 |
| `auth5-2e8d6f10/review.json` | 正确注销诊断：原47/47、独立9项全过，退出0，四个自有测试库清理 |
| `submitted-98fadc88/review.json` | workspace30/30，退出0，自有一个库清理 |

前两条在忽略的`target/review-round6-auth-finish/`，第三条在`target/review-round6-evidence/`。
startup/kill/guard可用同一QA的`--startup-only`、`--startup-only --startup-kill-path`、
`--guard-only`重现，不启动真实子进程/数据库/网络。原始日志私有，不提交凭据或生成环境。

最初额外的“错误响应最终端点”观察使用了worker返回的请求起始URL，无法定位隐式跳转后
的HTTPError端点，统筹不采纳它为产品失败；已修观察方式，保留旧中间结果ecdc0b0e取证，
以最终2e8d6f10的403/401/行数不变及同UUID检查为准。没有改写失败结果或伪造通过。

A批仍需按`docs/coordination/workers/R6E-W2-A-FIXES.md`关闭注销/完整断言和清理问题。
继续原W2、原分支，不新增worker；额外交付的E2/E3/E5基础证据保留，不重复派已过用例。
之后B只补E3来源限制等未决项，C补有数据迁移/E4余项。root、集群写、真实DB/账号/已有
Keycloak/网关/NFS/配额/部署切流均未执行；4190保留，尚未正式接线。
