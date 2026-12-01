# 原 W4 R30F：按 W2 正式响应读取用量、来源和时间

沿用原树/分支，从93fe624/9f01d94继续；保留未跟踪旧测试。读中央R30-REVIEW报告。
原7项目标通过，不返工主题/位置布局/旧SSD退出。产品未发布。

真实W2 ca82f15响应：home.quota.usage_status、usage_observed_at、usage_source（不是Home顶层）。
home.disk_usage可能是{status:unavailable,source:coder_agent,used_bytes:null,observed_at:null}，
同时quota中有有效NFS内核用量。当前??优先选unavailable Agent的source，并漏采样时间/过期状态。

1. HomeCard选定一份有效观测后，其used/time/source/status整组使用；有效disk_usage走原逻辑，
   旧NFS fallback读quota正式字段，unavailable Agent不能遮住quota来源。真实0有效，缺记录未知。
   不拿配置updated_at或另一份观测时间填补，不造filesystem available；保先前容量/目标语义。
2. 改你自己的fixture/测试为W2正式嵌套结构，不能靠手工顶层字段维持假绿。中央
   scripts/review/r30-portal-boundaries.test.tsx的两项须通过，原3项位置及相关home测试仍过。
   API类型/契约有新增字段，按正式类型接，不靠大范围类型断言掩盖字段路径错误。
3. 位置未知/过期/多副本维持；与W1/W2的path未知表示对齐，不猜节点、路径或显示未验证的新位置。
4. 目前BackupSection仍泛称“整个个人磁盘卷做快照/增量”，旧NFS实际是文件备份，改成按后端/
   服务端模式说明，只有Longhorn才说整卷快照。HomeCard不把NAS公共共享职责排除在外；本处只
   解释备份位置和当前个人盘数据位置独立，不把所有用户都说成Longhorn。无需重做备份功能。

局部目标测试与必要类型检查即可，截图只在有实际布局改动时补。小提交及docs/reports/W4-R30F.md。
与W1/W2可同时修，先消费W2正式样例；最终接口联调等W2接W1。不部署/改真实数据/启停工作区，
不新worker/自动消息/全矩阵/SHA审计；不改W1/W2/W3产品。
