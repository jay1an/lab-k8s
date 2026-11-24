# 原W5：离线Home闭环增量验收

等W2/W3首条链路可运行后发送；不要等所有镜像、UI或计算节点。沿用原验收工作树，不新增worker。读中央`docs/coordination/workers/ROUND21F-OFFLINE.md`及本人W5-R21，已过测试不重跑全矩阵。

第一批用临时随机PG、真实Policy HTTP、真实Runtime执行循环和受控Kube替身：管理员申请→未经手补的真实desired-state→Namespace/PVC→模拟CSI/初始化结果→产品自己观察并回报→公开Home Ready。禁止测试直接SQL改Ready或自行手发READY掩盖缺产品链。另验未Bound/错owner/初始化失败不Ready、新旧任务执行器互不抢任务、扩容目标与实值分离、同人多workspace共一PVC/停止保留。

第二批消费W4实际LiveApi：Home备份路由正确；手动任务→标准Longhorn对象→pending/running/成功或失败→任务读取→页面刷新及last_success。失败不改成功时间、无target明确阻断、重试/进程重启幂等；自动设置确有标准RecurringJob投影，不仅数据库开关。CRD替身须按W1所选官方schema，不手造不存在的字段。

W1核对真实镜像清单非空、实际缓存完成度、渲染后compute数据面限制/系统盘排除；下载未完独立列前置，不阻塞本机代码复验。保一条CPU停止/退账回归，真实CSI/RWX/NAS恢复留现场，不能因缺实机判代码失败或把parser测试当执行完成。

每个失败给具体producer/consumer/触发与最小复现，报告`docs/reports/W5-R21F.md`。无sudo/SSH/真实集群写/真实库/Secret/下载，无整树SHA/旧回退包/认证GPU全矩阵。
