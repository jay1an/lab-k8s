# R16F统筹验收：旧三项关闭，SSD真实消费者仍未贯通

2026-11-19（新加坡）。五份新报告已读，W1 c4dbaf0、W2 29218b3（产品6e582c2）、W3 1227290、W4 f9aa852（产品65d6486），W5使用用户放到中央的W5-R16F.md。W4原工作树仍停db81f75 detached，统筹从已交ref归档源码，避免把旧工作树误当最新修订。所有评审都在自有target副本；未修改worker源码/未跟踪QA，未合产品或现场读写/root/下载/部署。

## 已通过，不返工

- 上轮三项关闭：公开契约样例4/4、有效身份继承及关联准入6项通过、首次同步原React回归及展示3项通过。
- SSD模板新增目标4/4通过：/work挂载形状、缺claim/未Ready拒绝、Scratch正数拒绝；W3原23项及W1原65项的W5证据按实际范围接受，不重做旧CPU/认证/Home/GPU/SHA矩阵。
- W2真实HTTP原flow通过，确有独立迁移、任务领取/回报和基本角色检查；W1确有真实临时文件复制/恢复模块。与整条业务接通分开验收。

## W1：复核两项，新增四项，共六个目标失败

W5的/data根盘回退、users父级符号链接逃逸均复现，注册仍返回READY并产生目录。另补实际适配器/文件消费者：

1. `quota.limit()`写了上限，但没有`assign()`和project inheritance读回；READY目录实际projectID=0、inherit=false，设置一条project quota记录不等于文件被它限制。
2. 没有按统一UID/GID发布目录归属，FakeQuota.owner仍为运行进程1000:1000而登记10000:10000。真实root执行时也不能靠mkdir/chmod给用户访问。
3. 备份元数据在文件树顶层覆盖用户自己的`manifest.json`，restore又跳过此名，恢复后用户文件丢失。应将平台元数据与用户文件树分开；空目录/连续备份也需保留真实语义。
4. 注册第二用户调用nfs.ensure仅传当前一项，既有ExportManager会替换整片段，第一用户导出被移除。FakeNFS实际entries只剩第二用户；应由完整受管登记生成，保留其它用户/Home片段。

六目标：[新增目录/备份消费者](../../scripts/review/fixtures/r16f-storage-consumers.py.txt)、[W5挂载保护](../../scripts/review/fixtures/r16f-w5-mount-protection.py.txt)。只用临时目录与假内核，不声称真实EDQUOT已测。

客户端另有实际接线缺口：W1请求`/internal/v1/ssd/tasks/...`，W2实际路由是`/internal/v1/storage/ssd/tasks/...`；W1要求task.revision而W2无该字段；测试fake还接受`completed`，W2只支持READY/FAILED等。没有任务执行循环把client和executor连起来。本机客户端原用例受继承代理影响一次502，任务内清除代理后2/2通过，不把环境误差当产品回归；生产内部调用仍应复用既有runner的内部代理处理。

## W2：实际HTTP＋随机PG新增五目标均失败

1. 创建同步任务后`GET sync-settings`不返回active_task，页面会显示“无”，也无法启动活动任务轮询。不能拿样例/解析测试代替真实DTO。
2. sync FAILED把ssd_spaces一起设FAILED；随后手动同步409，备份失败错误地禁用了独立工作盘且无法重试。
3. Portal/公开契约的`POST /admin/users/{id}/ssd/provision`实际404，管理员开通/重试按钮不可用。
4. 1GiB任务已领取后目标改2GiB，旧任务报告仍200，并将新目标标READY但effective仍1GiB；无配置代次绑定，lease/attempt不替代revision。
5. 不先保存同步设置、直接首次手动同步时，成功报告后last_success_at仍null；只UPDATE不存在的设置行导致成功时间丢失。

复现：[真实handler消费者](../../scripts/review/fixtures/r16f-policy-consumers_test.go.txt)。所有目标均走HTTP，独立r15_review随机库在finally中DROP成功；原flow仍通过。初始NOT_CONFIGURED响应的space_id/owner_id/updated_at=null也与当前只允许string的schema不一致，此项是源码对照，未计入五个实测失败。

仍未完成的明确功能：节点/挂载/UUID和容量承诺锁、统一UID/project绑定、备份目标可用性、定时同步main循环、desired-state/admit/helper/Decision的SSD可信字段、领取任务中的实际执行输入。W2报告承认这些未实现，不能把依赖方向改为等待W1编写后端API。

## W3：消费者目标通过，但守卫顺序与接线未完成

`terraform graph -type=plan`实际图中workspace Deployment不依赖ssd_binding，只依赖旧lab_policy_gate。SSD守卫是孤立资源，失败不能保证其它资源不被并行创建；4项plan目标通过不能证明apply前无副作用。[图检查](../../scripts/review/r16f-ssd-guard-dependency.py)返回ssd_guard_is_dependency=false。这里只证明依赖缺失/存在并行风险，未声称已在现场创建Pod。

W2没有ssd_claim/ssd_ready生产者，Runtime desired-state/controller/Decision也尚未接，故当前fixture helper通过不等于真helper通过。需W2先交内部小提交、W3消费；所有guard/网络/Root保护不得用空目录或任意hostPath绕过。

## W4：按钮接受，管理员交互两目标仍失败

- PENDING配置24次轮询后仍静默停止，既不刷新也无暂停说明/手动入口；本轮延长至10分钟的逻辑只改了个人同步页。
- 管理员在用户A输入容量5GiB后切到B（目标2GiB），输入框仍5，草稿会带到另一个用户。保护草稿不能跨目标用户保留。

[实际组件/假时钟与切用户目标](../../scripts/review/fixtures/r16f-admin-interactions.test.tsx.txt)2/2失败；首次同步目标仍通过。接口联调要使用W2的真实JSON及开通/重试路由，不只页面mock。没有本轮真实浏览器/集群验证。

## 下一轮与边界

[R16G五份提示词及顺序](../coordination/workers/ROUND16G-SSD-FLOW.md)：五人可同步收到。W1先修六目标/执行循环，W2先交真实内部契约小提交再继续业务；W3先修guard依赖、后消费该提交，W4先两交互小修后对齐真实DTO，W5对小ref增量验并完成实际Policy→W1任务回报→helper/模板→Portal链。不新增worker，不重做已关闭修复；只/data对应SSD、保留系统盘、原用户workspace/Home/数据不动，硬配额/NFS/直RPC隔离仍联合验收。

本机证据目录：`target/review-r16f/coordinator-ae84e48b/`，含归档refs.json、storage-review.log、policy-review.log、portal-admin-review.json与workspace的ssd-plan-graph.dot。测试不依赖真实SSD或sudo，功能补齐后再准备一个可审阅的现场包。
