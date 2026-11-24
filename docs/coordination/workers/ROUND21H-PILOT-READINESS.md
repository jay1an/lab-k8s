# R21H：修阻断并准备真实试点

读中央`docs/reports/COORDINATOR-R21H-REVIEW.md`、W5-R21G及R21共识。沿用原工作树/目录权限、无额外SHA/回退包；worker无sudo/SSH/真实集群写/Secret/用户文件权限，仅W1按原规则下载。旧CPU工作区已恢复，不动其Home。

| Worker | 发送时间 | 任务/依赖 |
| --- | --- | --- |
| W1 | 现在 | 13镜像层已齐，本地修OCI manifest与全名；补init镜像/最小安装材料，不重下 |
| W2 | 现在 | 修claim SQL、target启动配置、自动设置desired、动态PV校验四项；先交小ref |
| W3 | 现在 | init真实准入/配额门及PVC实例绑定先独立做；消费W2小ref后组合，准备窄范围部署差异 |
| W4 | 暂停 | DTO/交互目标已接受；真实网页阶段再参与 |
| W5 | W2/W3组合后 | 动态PV、真实cmd环境、claim/自动设置/init准入及镜像标准读取增量验 |

**W1/W2/W3同时发送。** W2先在绝对`/home/jay1an/coder/worktrees/w2-round6-auth-evidence/contracts/r21/HANDOFF-R21H.md`写实际ref/启动命令，W3只读消费；W1更新自己的HANDOFF。W5不等镜像安装，但不能把失败代码写成仅现场前置。

下一次审可部署的小变更与真实组合证据，不接受各自fake测试代替跨方接线。安装/导入命令只准备，实际执行由统筹安排用户终端窗口；不自动全量部署或删除旧存储。
