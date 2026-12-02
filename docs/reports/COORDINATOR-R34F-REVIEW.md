# R33 GPU转W5，R34迁移只续中止/卷交接

2026-12-02，新加坡时间。读W1 4db054a、W2 ea9d922/6d1b8a1、W3 0f6e6e8/92cfc08。

## GPU候选已合流冻结，可独立验收

W1六个小提交已合入中央a777621；正式GPU候选冻结 **157984982c80f0e5b4789fc78c7eb52926bf1709**，不含尚未接受的R34迁移产品。最终真实镜像配置在`deploy/candidate-artifacts/r33-gpu-pilot/{candidate-image.json,final.tfvars}`，保持r22a、1CPU/2GiB/1T4、Jupyter开启、models/datasets只读，无Scratch，CPU模板未改。

中央实际运行同一r33h镜像：两个UID的NSS/身份、Torch/Jupyter导入、Home写入通过；模板ensure-dev通过，Jupyter status/lab及code-server health均200。原smoke最后因映射UID文件清理失败返回1，自有临时目录已通过rootless unshare删除。统筹仅修QA脚本：清理自有subuid文件、HTTP非200返回失败、信号回收、默认输入改为当前源码；复跑完整入口exit0、全部目标过，没有修改镜像或工作区产品逻辑。

真实OCI仍为已验证的c6520313… manifest、908020… config，未重新导出/下载。真实最终profile检查与Terraform求值2/2过，fmt已过。证据`target/review-r33j-entrypoints/{smoke.log,review.json,central-smoke.log,central-review.json}`。

`test ! -w /`只证明非root权限，**不证明内核只读根挂载**，已改标签为root-dac-readonly。此项及真实T4运算仍须准确区分离线/现场证据。现在原W5只验这份GPU候选，迁移问题不再阻塞GPU。无节点导入、Grant、模板发布或用户工作区启停。

## R34上一轮原四项已关闭

中央原样运行r34-migration-review.py：W2原两测试、实际Admit/Runtime任务/错误owner/审计、真实CLI→W3 adapter、plan只读均通过，**4/4 suites**。不再重派这些旧问题。W3原plan/copy/adapter/render测试通过。

## 中止路径两项仍失败

新增可选`--abort-boundaries`，仅自有PG、真实W2 CLI，以及刻意给错PV的模拟kubectl；测试只模拟Python root guard，没有取得root或访问实际PVC：

1. W3 operator先调用真实W2 abort，再验证PVC。错误PV时返回“writes remain blocked”，但实际迁移状态已变为CANCELLED，旧Home已被恢复，保护未保持。必须先恢复/核对实际旧绑定，再解除门控；验证失败不可先改DB。
2. W2 abort留下该迁移的PENDING任务（1条），随后begin失败`an open storage task blocks migration`。要撤销本次任务/租约并拒绝迟到上报，保留审计历史，才能正常重试。

当前增量结果 **4 passed / 2 failed**，旧四suite保持绿。证据`target/review-r34-migration/review.json`。已DROP所有自有库并停止PG，未碰真实管理员。

## W3卷交接仍缺关键步骤

实际render只产出PV/PVC/Quota，预绑定的volumeHandle是新造的`lab-home-913005ccde2e4ecca9878dd770bcaf98-r34`。中央只读查询该Longhorn Volume不存在，包中也没有创建后端卷或核对已有卷的步骤。静态PV引用的应是已有Longhorn卷；官方[卷创建说明](https://longhorn.io/docs/1.13.0/nodes-and-volumes/volumes/create-volumes/)及[静态PV示例](https://longhorn.io/docs/1.13.0/references/examples/)均区分后端卷与PV绑定。这是渲染方案缺步骤，不能把生成YAML当作真实磁盘已经可创建。

另用隔离目录证实：目标目录已不存在，只要旧checkpoint complete=true，copy仍返回ALREADY_COMPLETE。switch也未绑定真实复制/读回及canonical PVC证据。需将checkpoint绑定到实际源/目标卷、验证后才切换；不要求全盘SHA。证据`target/review-r34f-operator/review.json`。

原W2仅修任务中止，原W3修中止顺序、真实后端卷及复制/PVC交接。两份可同时发，最终接线有依赖。W1/W4暂无新任务；原W5独立验GPU。r8-admin迁盘/r8-member与试验清理授权保持，旧服务/路由/目录均未变。另已准备只读主机元数据收集入口，供用户终端sudo获取必要事实。
