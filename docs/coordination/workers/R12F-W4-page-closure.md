# W4：保留已过部分，定点补四项

沿用原工作树/分支，保留改动，安全合入 `coordination-round12-review-v1`。读中央 `docs/reports/COORDINATOR-R12.md`。

统筹用你正式构建＋W2配置＋真实A1后端，在真实浏览器完成9项登录退出/换账号检查，全部通过，相关前端23项也过。不要重做登录模块或旧矩阵，不恢复退役的4320/4302/4190。当前入口是 `https://coder-candidate.lab.internal/lab/`。

只补四项：

1. **生产构建缺锚点明确失败**：统筹清掉VITE_IDP_*后，正常production npm run build仍exit0、JS里trustedIssuer:void 0。示例和Docker args不构成校验。加简单必需输入检查，保留W2正确env构建成功，不引入发布框架。
2. **当前真实无GPU形状**：control节点capacity/allocatable GPU=0，physical_gpu_count=null，gpu_devices=[]，GPU source unknown，其它fresh。现在GPU区和逐卡展开仍出现。解决该已知无GPU控制节点，但不能把所有null当0或隐藏有GPU而驱动失联的计算节点。用真实形状和一个反例验证。
3. **型号分组不能重复全体总量**：各型号卡片都取snapshot.summary的allocated/remaining，异构两型号显示同一全局数。全局数单列一次；没逐卡分配证据不生成按型号已分配数，不改后端契约。
4. **收口Coder导航方案**：官方v2.38.7 Navbar按permissions.createChat决定Agents显示，不能只写AI_GATEWAY_ENABLED=false就预期消失。提供当前版本有效配置/组织策略并验证；若无直接开关，交最小UI改动提案及影响供统筹选，不重建整个上游、不碰许可检查、不删工作区连接Agent。别转给本轮暂停的W3。返回门户支持链接保留，实际未部署就写未部署。

只改原W4范围与 `docs/reports/W4-R12F.md`。不sudo/集群写/读live私有凭据。W2已过，不改它文件。目标测试通过后交短报告，不要整包SHA、完整发布包或重跑全部旧浏览器矩阵。
