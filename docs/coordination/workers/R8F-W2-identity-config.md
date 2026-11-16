# 原W2：先关闭身份/配置阻塞，给出能被消费的阶段输入

继续`worker/w2-round6-auth-evidence`，保全现有成果，不新分支。读中央
`docs/coordination/workers/ROUND8-FIXES.md`和`docs/reports/COORDINATOR-R8.md`。
负责原candidate-config、Policy部署/脚本与身份候选；不改Portal/Runtime/Storage源码。

1. 优先实现原R8追加的OIDC-only和IdP退出配置。新隔离run用官方配置禁用password与
   GitHub（含默认/继承/自定义来源），中文sign-in text；处理好私有bootstrap与受控管理
   恢复后再启最终配置。实际authmethods仅OIDC启用，直接Coder登录页也不出现三选一。
   未知注册保持关闭；成员/独立Lab管理员的五位密码和UUID保持正确。
2. 仅在新realm/client精确登记`<public_origin>/lab/signed-out`退出回跳，给W4校验后的
   issuer/client/end-session/固定回跳字段及真实活handoff，私有fixtures权限/TTL/进程
   生命周期沿用R7。不用W4自行补字段的handoff冒充后端完成。当前4302不原地改或重启。
   自检须实际走官方OIDC；完整退出/再次输密码由W4真实浏览器验收，不能只交协议模拟。
3. 修Policy清单的必要环境输入，数据库/Coder读token/CSRF/分角色token用明确同Namespace
   Secret引用，Coder API URL指向3000，Resources令牌有来源。去掉envFrom后不能丢输入；
   清掉旧Secret中的8080/过时bootstrap等不一致值。普通成员不拿owner/服务凭据。
   audit区分value与valueFrom，检查缺项/空值/错误引用/错误端口与网络来源，不能仅补一个
   合成digest就通过；真实镜像digest最后与W1合流，不填假hash冒充可部署。
4. 合并/适配已有LabPlatformCandidate与新增LabClusterCandidate，给W1/W3单一明确的
   部署输入契约。修阶段循环：两实际UUID已得而模板未发布时，能输出W1 Home及W3
   Namespace/有限准入输入；模板未就绪只阻止发布/开放工作区，不阻断前置存储准备。
   区分“身份已知”“基础设施可渲染”“普通成员可启动”，不要把review/自报verified=true
   直接叫整体ready。初始零额度、Home Ready、准入就绪、模板发布、正式预算的顺序明确。
5. 修精确URL/默认端口、userinfo（原始空@也拒绝）、callback同origin、AllowedOrigins唯一、
   Secret归属/类型、普通成员模板ACL与规范用户名/安全SQL字面量。登记检查复核实际
   workspace/build/owner/template/version/binding，缺ID或错build拒绝。明确可信观察来源，
   不以caller自报的labels/verified字段代替真实查询证据。
6. 交实际新IdP集群配置/realm-client初始化和Coder/Policy阶段渲染/seed/可信模板ACL操作
   程序，凭据只引用；现场建号/模板写入留operator。不要只有true开关说明。与W1约定
   新PG三库/角色引用，与W3约定内外listener/网关实际来源/双UUID输入；W4只读公开字段。

只跑受影响正负对照和新候选OIDC/退出前置，不重跑旧49/32项。用中央
`scripts/review/r8-pilot-input-probes.py`中W2反例复现并修；允许适配新接口，不把错误行为
改成预期。可在私有随机PG做seed实测，不用旧/真实库。交`W2-R8F.md`与新候选有效期、
source_ref/严格handoff路径、给W1/W3的准确消费命令。无需root/集群写，不自动消息其他任务。
