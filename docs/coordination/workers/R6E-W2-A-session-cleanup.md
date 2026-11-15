# 原W2，R6E分批验收A：只完成E6清理与E1撤销矩阵

最新提交4247ece已复验，当前按[A批精确修订](R6E-W2-A-FIXES.md)关闭确定问题；
已通过基础证据不重做，本文保留为A批原定义。

继续现分支`worker/w2-round6-auth-evidence`，当前提交`b64edf0`；保全工作树，不重建分支。
你仍是原W2，不新建worker。本批范围由统筹调整为**只做E6和E1**，完成后交A批验收。
原E2/E3/E5及E4余项仍待后续验收，不能宣称R6E整体完成；本批不再扩展workspace脚本。
先读统筹目录的`docs/reports/COORDINATOR-R6E.md`最新续验和原R6E E1/E6定义。

## A1（E6）：先让实验正常、失败、中断都收干净

修`auth5_oidc.py`及本批新增实验共用的进程/数据库生命周期，不代改其他worker目录。
Popen成功即登记，wait启动检查抛异常时也应清理；终止后wait，必要时kill后再wait。
只删除本次实际成功创建的随机库，只停自己启动的进程；DROP失败应明确报告，不静默吞掉。
唯一输出目录0700、日志/结果0600；当前workspace原日志实际为0664，不能沿用报告的0600说法。
自己的Coder config/cache也隔离，不写用户默认配置，不改共享Keycloak/JDK/provider缓存。
原始code/state/Cookie/token/密码不能进入报告或普通调试日志；仅输出必要判定和合成账号ID。

必要验证：正常退出；Coder启动检查异常/超时；运行中Ctrl-C；清理数据库失败时正确报告。
每项给本次创建/退出的进程和数据库数量、残留检查；不要按prefix扫删别人实验。
统筹`python3 scripts/review/r6d-auth-review.py --startup-only`只检查helper失败路径；
如果你采用外层注册表清理，补相应main级故障注入证明，不为迎合旧测试强改设计。
故障注入可用假子进程测异常分支，但至少有一次真实回环服务成功退出/中断后的残留检查。

## A2（E1）：六种动作，同一个A的Cookie和API token，B对照

真实Keycloak26.8.2/JDK25与固定官方Coder v2.38.7，自己的随机PG库及合成账号。
不要复用旧脚本reset Alice后读取Erin的测试。每种动作独立准备A，或明确恢复前置条件；
不要让上一行动作留下的停用/注销/过期状态污染下一行。管理账号与被测成员账号分开。
每行动作之前，用A的Cookie和A的API token各GET `/api/v2/users/me`，确认200且ID同为A；
B的Cookie/token也先确认200和B的ID。显式命名各会话，不用覆盖的fresh_opener变量。

必须实际执行的六行：

1. IdP管理员重置A密码。
2. IdP停用A。
3. IdP注销A的用户会话（真实管理API，不只是删本地CookieJar）。
4. Coder对A当前Cookie执行logout。
5. 管理账号通过官方API suspend A。
6. 显式删除A一个已确认可用的API key。

每行动作先核对管理API成功状态，再记录A Cookie/token的后续状态和ID、B仍可用且ID正确。
不能预设IdP动作会撤销Coder，或预设logout会注销全部key；诚实记录实际语义。
读到其他用户/起初就过期/管理操作失败时不得算通过。生命周期足够长，避免过期假阴性。
删除token使用真实key id：CreateToken→GET users/<id>/keys/tokens/<token_name>→
DELETE users/<id>/keys/<key_id>；`lifetime`为纳秒，3600000000000是一小时。
API token header用`Coder-Session-Token`；Cookie写需正确CSRF，不能拿缺CSRF的失败当撤销。
路径/字段以固定`target/review-round1/coder/codersdk/apikey.go`、`users.go`和实际二进制为准。

形成矩阵：动作、目标ID、动作状态、A Cookie前后、A token前后、B前后。
说明正式接线时哪些动作需要另调Coder API、何时确认完成、失败怎样显示；不实现现网同步器。
六行动作均执行、同人/对照校验正确、清理通过，才给A批成功；不可把表头或未测项算完成。

## 现成输入与交付

Keycloak/JDK已校验解压在：
`/home/jay1an/coder/development/target/review-round6-joint/auth5-inputs/unpacked/`
下面`keycloak-26.8.2`、`jdk-25.0.5.0.2+1`。JDK只读复用，Keycloak复制到自己的唯一目录。
官方Coder：`/home/jay1an/coder/snapshot-2026-11-13/server/coder-2.38.7/binaries/coder`。
PG16测试服务127.0.0.1:55432，用户labpolicy；仅自己的随机库，不连接真实集群数据库。
无需模板、provisioner、GPU、Kubernetes、root或额外下载，E4不会阻塞本批。

交源码/测试及`docs/reports/W2-R6E-A.md`，更新AUTH5-EVALUATION当前结论并标注历史章节。
给准确source_ref、完整可重跑命令、六行实际矩阵、清理证据和失败项；生成数据/凭据不入Git。
已接受的五位密码/同UUID转换保持，不重做其他worker检查，不把未做E2/E3/E5写成通过。
不执行root、集群写/server dry-run、真实库/账号/已有Keycloak、宿主socket/NFS/配额、
网关/DNS/TLS或部署切流；4190和旧平台保留。统筹只指导/合成/验收，实现由你完成。
