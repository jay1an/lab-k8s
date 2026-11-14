# 给W2：候选配置、只读token与恢复核验修订

你继续W2。基线 `coordination-round6-review-v1`，先读ROUND6-FIXES、COORDINATOR-R6与AGENTS。
在原干净工作树建立 `worker/w2-round6-fixes`。范围`services/lab-policy/`（排除coderaccess）、
`deploy/candidate-config/`及自己的报告；共享契约和上游Coder不改，不新开worker。

需要关闭：

1. 与共同参数一致：Coder内部是`coder.lab-coder-official.svc.cluster.local:3000`，
   AccessURL无`:443`，wildcard是`*.apps.coder-candidate.lab.internal`。正常嵌套应用子域可用，
   browser origin默认端口规范化，AllowedOrigins与实际请求匹配；仍拒绝userinfo、path、query、
   通配origin和不受信公开主机。不要为了自家样例硬性禁止W3/W4共同输入。
2. 只切example的environment/production_ready就能渲染111/222/333假ID，必须堵住；增加已核验
   账号/模板身份的输入证据/白名单契约，实际candidate拒绝示例和未知映射，不虚构真实ID。
3. 配置对照main.go真正可启动：补Coder只读token的Secret引用、bootstrap admin、
   Coder namespace/service/3000、provisioner身份、公共8099/内部8100、Resources等。
   Secret引用最终应是可消费的K8s secretKeyRef/明确安全渲染契约，不能直接把`secret://`字符串
   填给现有程序；处理跨namespace Secret不可直接引用的问题，值不入Git。helper私有环境与W3一致。
   对全部Lab镜像/版本/校验来源要有明确输入，缺digest时保持blocked，不称可部署。
4. seed SQL参数化或正确转义，实际隔离PG执行含中文/单引号显示名的配置；初始化管理员确实
   进入独立platform_admins，池、模板和批准规则读回一致。不能仅检查输出含表名。
5. 恢复比较覆盖platform_admins、budgets、全部ledger占用/预留、Home UID/GID/project/卷/配额
   强制状态、binding的owner/template/version/build/reservation/revision/home、reservation的owner/
   build/grant关系、grants限制/撤销、template映射、审计及必要控制状态。保护ID和关联，不只挑几列。
   合成数据需包含非空grant、管理员、GPU预留等；逐项变更保持行数相同仍检测到，错误信息不吐凭据。
6. --self-test改为自己创建的随机库、try/finally清理，绝不能先DROP固定名；只清理自己本次创建对象。
   DSN须保留认证/TLS/选项语义，不把真实密码打印/写入代码。普通自测限制回环，不触碰真实库。
7. 更正鉴权矩阵：Premium service_account失败不代表无只读token。统筹在官方v2.38.7实测
   `scopes=[workspace:read,template:read,user:read]` mint201、读取200、建号404，all正对照建号201。
   见`scripts/review/r6-official-token-probe.py`。请用实际有数据的合成workspace/build/parameters及
   跨owner读取补齐最小scope，验证创建/启动/改规格/删除工作区、改用户/模板等写入被拒绝。
   说明专用普通账号、角色和只读token的保管/轮换/撤销；不要请求真实owner全权限token或默认建议付费。
8. 登录是201，修复兼容脚本按200取session的问题，场景有明确断言和失败退出码，输出脱敏。
   用户已明确新设/重置必须支持5位；追加阅读 `R6F-W2-five-character-auth-evaluation.md`，先评估无fork替代方案，不改制度。用户名/免真实邮箱方案统一使用不可变身份的内部保留域
   标识，梳理旧空邮箱/改名/UUID和原hash保留、官方Cookie/CSRF/回跳；不要一处username@一处UUID@。
   本轮交具体无fork适配设计与可跑本机证据，不把仅跳转官方邮箱login标成用户名登录闭环。

统筹复现 `scripts/review/r6-candidate-probes.py --section config`。
实际PG测试、Go测试/vet、严格配置负例都要跑，报告`docs/reports/W2-R6F.md`。
真实备份恢复、Secret创建、Keycloak配置、集群写/server dry-run、root仍留联合验收。
