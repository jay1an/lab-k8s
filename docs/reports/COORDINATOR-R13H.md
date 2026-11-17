# R13H验收及R14新需求

2026-11-17，新加坡时间。原W3 474653c/c749655已合为中央6ceee16/6e70580。新需求由用户明确提出：实现管理员改Home容量后真正生效，并进行真实工作区创建/停止释放/权限试验。不是继续重复R13包内启动问题。

## W3验收

- 中央按显式模式更新回环协议复测，free-gate 10/10、授权ACL协议10/10（各含既有W1安装验证）。profile/Home/CA实际传入、免费模式组织可见且不调用ACL、授权协议PATCH+user_perms/group_perms+GET读回正确。现网仍无模板细粒度许可，未发布模板。
- 授权模式下错误ACL读回、未知500均正确失败；带正确私有CA的实际HTTPS握手仍通过。
- 新增明确负例 `detail=execute transaction: update template metadata: database connection unavailable` **仍被接受**，因为实现仍使用子串识别。before/after GET非200转{}比较、直接底层publisher默认free-gate的风险也尚在。三项小修并入W3下一轮部署接线任务，不另派新worker/重做全套。
- 真正第三身份gate/Pod拒绝、Runtime、NAS配额、终端/IDE仍待集成和现场；协议正例不算真实集群已保护。

证据：`target/review-r13h/free-gate/entry-results.json`、`licensed-protocol/entry-results.json`、`publisher-errors.json`。

## 新需求中的实际缺口

1. Policy `UpdateSubject`目前只改budget，已有Home容量修改没有真实任务；`RequestHomeProvision`遇READY直接返回。
2. W1目前明确拒绝改变旧quota；静态空StorageClass的PV/PVC不能被假定可直接在线扩缩容。
3. claim SQL必须JOIN namespace_status.ready=true。现场Runtime未部署、两Namespace不存在，所以只安装NFS/root服务也不会让任务自动领取；不能手填数据库ready代替控制器上报。
4. 当前请求创建时就写homes.hard_limit_bytes=目标；新流程须区分已批准目标与最近实际回读值，避免页面看起来已落实。

## 执行安排

新共同契约 [R14-HOME-QUOTA](../../contracts/R14-HOME-QUOTA.md)；仍用原W1/W2/W3/W4，不新增。W1硬配额/维护重绑，W2原子预算任务/报告，W3 Runtime投影和实际执行包+三项小修，W4目标/实际/状态与反馈。

前端、注册表、Policy报告、真实卷和磁盘硬限额要在共同链上验证，不能只拿4份组件测试作为完成。停止/删除工作区只释放真实计算占用，Home和其quota保留。当前100Gi仅为已有预算，代码和部署不写死。

统筹已新增只读部署前检查 `scripts/review/r14-home-readiness.py`，实际确认Runtime不存在、三存储unit未安装、两Namespace不存在、Policy内部desired-state可读但两用户namespace_ready/home_ready均false，没有领取/改写任何任务。公共结果位于 `docs/coordination/fixtures/r14-live-readiness.json`，不含服务token。

联合准备分A Runtime/Namespace状态+Home，B受控模板/有限准入+CPU闭环；[执行计划](../coordination/JOINT-HOME-R14.md)。W3当前余小修不再成为推迟准备Home的理由；新的内部扩展/维护执行代码就绪后冻结具体包，再进入已审阅的联合root步骤。当前无R14实际部署、真实DB迁移/预算修改或工作区。
