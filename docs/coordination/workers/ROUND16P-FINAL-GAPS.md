# R16P 原 W2/W3/W5 同时开始

本轮报告和关键目标已验收收口，下文为历史功能修复安排。**现在转 [R17准备包阶段](ROUND17-SSD-PILOT-PREP.md)**：原W1/W3两份同时，W5等包齐，W2/W4暂停；不再重派本轮已过目标。

**三份现在可以同时发，不需新worker；原W1/W4暂停。**

| 原worker | 现在做 | 最后的依赖 |
| --- | --- | --- |
| [W2](R16P-W2-scheduler.md) | 修自动同步资格查询SQL及真正loop | 不等其它worker |
| [W3](R16P-W3-expansion-config.md) | 把新SSD卷的扩容类/部署配置实际接入产物 | 不等W2，不重做已过控制器修复 |
| [W5](R16P-W5-complete-public-flow.md) | 完成公开API双用户Controller链、工作区删除后保留个人盘及无SSD CPU目标 | 独立项立即做；调度等W2新ref、扩容配置等W3新ref后增量合验 |

固定输入：W1 `2817c38`、W2当前 `f8e0a49`、W3当前 `458bf79`。W3两个控制器目标已由统筹通过；W2自动调度真实查询与loop两目标失败，见 [本轮验收](../../reports/COORDINATOR-R16N-REVIEW.md)。旧3个缺陷/基本8项不重派，不用旧ref继续等待已到位成果。

所有worker只本机合成/自有临时文件/随机PG finally DROP、缓存工具和离线产物。没有真实/data/系统盘/Home/workspace/集群写/root授权，不先让用户sudo试代码。下次汇总实际结果后由统筹决定能否合流准备联合实盘。
