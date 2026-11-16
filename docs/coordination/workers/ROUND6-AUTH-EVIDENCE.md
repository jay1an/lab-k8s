# R6E：仅原W2补齐鉴权验收证据

C2核心验收已过：正常31、独立15、针对性5和单独故障注入均通过；唯一v2测试模板格式小项随R7-W2完成。用户已选定身份路线，当前转[R7隔离候选](ROUND7-IDENTITY-CANDIDATE.md)，原W2/原W4，不重做A/B/C1。下文保留历史范围。

2026-11-16（新加坡）当前：C1已通过（原14、独立18、清理2），A/B/C1均关闭。
原W2只按[C2权限对照](R6E-W2-C2-scopes.md)补余项，不新增worker/分支，不重做已过测试。

2026-11-15此前：C1原13项及独立完整数据保持已证实，整轮仍需离线顺序/绑定证据/新脚本清理。
原W2按[C1精修](R6E-W2-C1-FIXES.md)收尾三组；A/B不返工，C2待后续，不新增worker/分支。

2026-11-15此前：B已通过（原19/19、独立入口9/9、真实49+9），A/B关闭不返工。
原W2进入[C1有数据身份迁移](R6E-W2-C1-migration.md)，C2写权限余项随后单派，
不新增worker/分支；本机通过不等于现网部署批准。

2026-11-15此前：B批原11/11、真实49+9通过，实际入口独立5/9；原W2按[B修订](R6E-W2-B-FIXES.md)
只修plain opener、相对form action、空userinfo三项。A已关闭不返工，C待后续，不新增worker/分支。

2026-11-15此前：A批E1/E6已通过（49+9、7+4），不返工。原W2按[B批](R6E-W2-B-origins.md)
只补客户端来源、逐跳跳转、Cookie和负例；C有数据迁移/E4余项留后续。不新增worker/分支。

2026-11-15此前：E1已独立验收通过（49+9），只由原W2按[E6-only](R6E-W2-E6-only.md)
补回收/真实中断/独立config与cache。输出权限/DROP失败已过，B/C待办保留。
下方是此前派工历史，不重做已过任务，不新增worker/分支。

2026-11-15较早A批复验：原47/47、30/30有基础进展，实际IdP注销404被忽略，
正确请求诊断已成功；原W2按[A批精确修订](R6E-W2-A-FIXES.md)关闭注销/断言/清理问题。
E2基础/E3回跳/E5元数据进展保留，不新worker/分支；B/C未决范围继续保留。

2026-11-15较早续验：b64edf0已跑非空workspace/scoped测试28/1，整轮仍未完成。
统筹改小批次，原W2先按[A批](R6E-W2-A-session-cleanup.md)完成E6+E1，再验E2/E3、
E5/E4余项；原总要求保留，不新增worker/分支。下方较早派工仅留历史。

2026-11-15首次验收：R6E只交起步实验，多数项目未做，整轮仍未通过。统筹已定位错误查询URL404，
正确接口job已成功；独立路径诊断9+2通过。原W2按 [续办指令](R6E-W2-CONTINUE.md)
在现分支继续本任务，不新轮次/分支/worker。最新[复验](../../reports/COORDINATOR-R6E.md)。

共同基线`coordination-round6-auth-evidence-v1`，集成分支`integration/review-round6-closeout`。
原W2继续，先读`docs/reports/COORDINATOR-R6D.md`和`R6E-W2-auth-evidence.md`。
W1/W3/W4本轮本机验收通过，无新任务、不新增worker/子代理。

R6D已修好标准转换和新会话同UUID；这部分接受，不重做。统筹复跑worker原29项全过，
但独立检查发现重置检查错用户、未登录就判断回跳、允许域未知身份自动建号；
非空scoped token与完整撤销矩阵仍未执行，启动超时清理仍失败。整轮未通过。

从此标签建`worker/w2-round6-auth-evidence`，保全现有工作树，不整体合入旧109c866。
R6D小提交已在基线内，不必重复导入。报告`docs/reports/W2-R6E.md`，保留旧报告。

统筹负责指导/合成/验收，实现仍由W2完成。现成JDK/Keycloak/Terraform/provider及本机
合成模板权限均已提供；不新增“等待外部模板”的前置条件，不以全部未测项作为下一轮结束语。
若实际失败，给重现命令、阶段、错误和必要日志摘要，再完成不依赖它的项目。

继续原root/现场边界：仅自己的loopback服务、随机库、无外部资源模板可写。
root、集群写含server dry-run、真实DB/Secret/账号、已有Keycloak、宿主socket/NFS/配额、
网关/DNS/TLS和镜像导入/切流留联合验收；4190及旧平台保持。
