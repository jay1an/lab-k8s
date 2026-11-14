# W2：修真正消费的部署配置，并完成已分配的5位鉴权评估

基线`coordination-round6-joint-review-v1`；先读ROUND6-JOINT、COORDINATOR-R6F及原AUTH5补充任务。
原干净工作树新分支`worker/w2-round6-joint`，不改上游/冻结契约/coderaccess，不新增worker。
范围仍Policy（排除coderaccess）、candidate-config及报告。

先修以下已实测缺陷：

1. 你的20项配置unit实际18过/2失败，更新旧hostname/secret标记/嵌套域名断言，与最终规格一致；
   保留负例，不删除失败测试。统筹旧脚本矛盾已在`r6f-candidate-probes.py`修正。
2. `policy.env`与`deployment.patch.yaml`必须来自同一完整配置。后者漏Coder port3000和其他
   监听/provisioner输入，应用到原清单后8080仍生效；同时没有image却summary=true。
   交可离线真正合成的候选入口，读回最终Deployment的image/env/Secret/listeners，再启动实际
   Policy回环验证投影3000。不能只断言自己输出含字符串，不能把REPLACE留在最终清单。
3. 将通过校验的origin规范值真正用于AllowedOrigins渲染，`:443`与省略等价；验证真实browser
   Origin和写操作CSRF通过，userinfo/path/query/非白名单仍拒绝。
4. 复用输出目录时，一旦缺digest/身份而blocked，不能留下旧deployment.patch；可选不可变目录
   或原子替换/清理自己生成的旧文件，异常也不得保留看似可执行产物。
5. 恢复比较覆盖所有权限/账本/审批/队列/幂等/池配置和控制修订表；当前漏resource_pools、
   desired_revision等。不要无条件减created_at/registered_at/audit时间：真实dump/restore保留这些
   值，应该用一个合成源库实际dump到另一个随机库，避免两次seed导致的不同时间被掩盖。
   逐项漂移保持行数相同仍拒绝，包括非空grant、task/idempotency和审计记录。
6. psql连接必须保留DSN的密码、TLS/CA及其他libpq参数，支持安全的完整DSN/PGSERVICEFILE等，
   不输出口令/DSN到日志。当前parse后只取host/port/user/db导致丢参，统筹已捕获证明。
   差异输出不得吐整行audit old_state/new_state；只输出键/摘要/字段名，不打印合成canary原文。
7. 分角色token注入需测试正确角色、旧combined兼容与重复凭据/冲突失败，不允许map覆盖造成
   同一token随机属于某个角色。候选配置必须交代旧envFrom与新env的优先级，不保留幽灵凭据输入。

AUTH5评估**继续完成，不采用你报告的A方案**：

- 用户要求新设/重置5位。直接写Coder密码表的运营方案在原补充任务中已明确排除，不能以“仅管理员”
  为理由重新推荐。合成hash写入只能是旧密码兼容测试，不是日常注册/重置实现。
- 原任务`R6F-W2-five-character-auth-evaluation.md`仍有效，最低交付没有完成：独立成熟IdP、
  5位新设/重置/4位拒绝、旧密码失效、官方OIDC回调/Cookie、旧账号convert-login前后同一UUID/
  workspace owner/Home。help有参数不能当无许可OIDC可用的证据。
- 可以用户目录解压运行，**无需root安装**。[官方Keycloak zip指南](https://www.keycloak.org/getting-started/getting-started-zip)
  当前给出26.8.2与OpenJDK25；先盘点已有资产，没有则下载官方可核验成品至自己的忽略目录，
  不改系统Java/PATH配置、不碰宿主容器socket。固定版本/来源/SHA，回环高位端口，`start-dev`
  显式只绑定127.0.0.1；开发H2或随机测试PG都不能被称生产持久化通过。
- 先跑真实IdP；协议模拟只可辅助定位。旧账号sub与Coder UUID映射、保留域email锁定、
  首次绑定/旧hash迁移限制、session/token撤销实际行为按原任务核对，不能假设自动继承。
- 普通账号受限read token还须对**非空**workspace/build/parameters与跨owner读取做正例，
  写入/启动/删除/改模板做负例；空列表200不够。原生PTY/IDE未现场运行继续标待验收。
- 真遇到阻塞交精确版本、命令、错误、已尝试的用户态解决办法，同时继续其他不依赖步骤；
  不再只复述“下一轮需验证”，不接现有Keycloak、不改变密码制度或自动选上游patch。

分别交小提交便于审查：配置/恢复修复、AUTH5独立实验与报告；后者放`services/lab-policy/`
下独立scripts/experiment目录，不能把实验放入生产启动链。报告`W2-R6J.md`与更新后的
`W2-AUTH5-EVALUATION.md`清楚记录实际命令/断言/证据，不再声称未通过的unit全通过。
真实Secret/密码/hash/DB/Keycloak不读写，root/集群写/真实恢复/网关不执行。
