# 原W2，修完A批：正确注销、完整断言、清理

最新f8d7267已经通过E1四凭据矩阵。当前唯一派工为[E6-only](R6E-W2-E6-only.md)，
本页保留历史，不再重做已通过的注销/矩阵。

继续`worker/w2-round6-auth-evidence`，当前`4247ece`，保全工作树。只需原W2，不新建worker/分支。
先读统筹目录`docs/reports/COORDINATOR-R6E-A.md`及原A批定义；本次只关闭以下A批问题，
不再扩展workspace或提前做B/C。额外E2及E3/E5基础证据已接收，不重做已通过功能。

## 1. 正确执行IdP注销并核对动作成功

当前`DELETE /admin/realms/<realm>/users/<id>/sessions`实测404，被忽略后仍记录“通过”。
正确使用 **POST `/admin/realms/<realm>/users/<id>/logout`**，统筹独立实测204，
Coder Cookie/token仍200，和B无关。将正确流程写回源码，不只改报告或放宽断言。
所有重置/停用/IdP注销/激活/Coder logout/suspend/删除key都检查管理API成功状态。

## 2. 断言矩阵中的全部字段

`observe()`现在只检查A Cookie，`expect_token`未使用；A token/B的结果只是展示。
改成同时断言A Cookie、A token、B Cookie、B token的状态和成功响应UUID。
为B实际mint一份有效API token并作对照。每行动作前先确认A/B所有凭据200、UUID各自正确；
动作后再按同一身份核对，不让其他行动作留下的无效状态成为假阳性。
尤其suspend不只检查管理API200；删除key前确认目标token仍200，删除后401、A Cookie/B不受影响。
原固定版本实际语义已由统筹独立核对：IdP三动作不自动撤销Coder；Coder logout令被测Cookie失效而被测API token仍有效；
suspend后A两种凭据401；删除目标key只撤该key。保留实测矩阵与需要显式Coder处置的接线说明。
若实测不同就给具体证据，不为了全绿跳过字段。六行均正确执行且全部断言成立才给矩阵通过。

## 3. 完成E6，交实际验证

普通startup异常→terminate/wait已经通过，不重写这条已有效路径。
`start_coderd`首次wait超时后的kill缺最后wait；Keycloak结束时的kill分支同样检查。
进程Popen成功即登记，所有终止路径最终wait回收；启动失败/超时/Ctrl-C均处理自己的资源。
库只在CREATE成功后登记（当前首个db提前登记），不按前缀扫删，不删除未由本次创建的对象。
清理失败应输出脱敏、有限错误并有明确失败结果，不能整体exit0却声称全部清理通过。

输出目录0700、日志/结果0600，创建时就保护；原run-7a7582a0实际0775/0664。
自己的Coder config/cache隔离；不改HOME、系统配置或共享JDK/Keycloak/provider缓存。
当前main的CREATE DATABASE已经在try内，不需要按报告中不准确的描述改它；核查真实控制流。

必须交：正常结束、startup检查异常、terminate不退出→kill后wait、真实回环服务Ctrl-C后的
无残留、DROP失败报告五类证据；可用假子进程做强制kill分支，但真实成功/中断检查至少一次。
统筹旧probe：`r6d-auth-review.py --startup-only`已过，`--startup-only --startup-kill-path`失败。
如果用外层注册表清理，提供对应main级故障注入证据，不迎合测试伪造实现。
不要把统筹包装器替你清理成功算作你自己的脚本已经清理。

## 本批交付

使用已就绪的Keycloak26.8.2/JDK25/固定官方Coder和自己的随机PG库，不需新工具/模板/root。
路径与完整边界沿原`R6E-W2-A-session-cleanup.md`。修后跑实际六行矩阵及上述清理测试，
交`docs/reports/W2-R6E-A.md`，更新AUTH5-EVALUATION当前结论，旧章节标历史。
写准确source_ref、命令、矩阵、成功/失败清理计数；只提交源码/测试/报告，不提交凭据、JAR、库、日志。
本批完成不等于R6E整体完成，B的客户端来源限制与C的有数据迁移/剩余写对照仍待验收。
不执行root、集群写/server dry-run、真实库/账号/已有Keycloak、网关/DNS/TLS、NFS/配额/
部署切流；4190保留。统筹仍只指导/合成/验收，实现由你完成。
