# 原 W5：完成剩余消费者与生命周期验收

本轮已交部分结果，后续按 [R16P剩余流程](R16P-W5-complete-public-flow.md)完成；实际helper/模板和推进时间续租进展接受，不必重做。公开API双用户与个人盘保留仍未执行，自动调度SQL由原W2修。

沿用原工作位置与现有QA，不新建worker/工作树/分支，不改产品。中央 `/home/jay1an/coder/development`，读 `docs/reports/COORDINATOR-R16M-REVIEW.md`、`docs/coordination/workers/ROUND16N-RUNTIME-CLOSURE.md`。W1固定 `2817c38`、W2固定 `f8e0a49`，三项旧失败中央已复测全绿，不再等W1或重复整批旧目标。W3当前 `8e8cc05`，新提交稍后用于Runtime回归。

**与W3一起开始，下面1–3不依赖其修复，现在做。** 每项有实际判据，有具体产品失败就记录调用并继续独立项，最终报告按最终ref整理，不再追加互相矛盾的旧“等待W1”说明。

1. **实际 SSD 消费者**：沿真实 Policy Decide/admit、实际lab-policy-helper输出到离线Terraform/模板与PodSpec，断言本人claim/UID/GID/READY贯穿；未Ready拒绝，旧无SSD CPU兼容。不是grep字段存在，也不是只证明公开申请201。用既有helper/模板fixture与离线工具，不重建整个平台、不下载provider。
2. **个人数据保留**：本人两个workspace引用同一SSD空间，实际stop/delete一个workspace之后，另一workspace仍关联同一空间；个人SSD/Home/PV/PVC/备份标识和临时文件保留。走实际API/Controller观察，不靠“按设计卷归用户”的源码推论，也不需要真实集群或已有验收workspace。
3. **推进时间的调度与租约**：手动/自动竞争一个活动任务、关闭后跨过调度周期不再产生自动任务；实际长操作下续租让lease_until向前延长，失租拒绝发布/旧attempt拒绝、重启后确认结果，成功重放不重复发布。不再只在固定时钟下测renew200；关闭只测enabled=false落库不能证明停止调度。所有时间线保持created≤completed≤received、有效租约或明确失租情形。
4. **W3新ref到后**：实际Controller两用户（32/48MiB、不同UID/project）从Policy DesiredState到fake Kube，再binding回Policy；保护身份fixture可以登记，空间/任务须从实际公开API生成，不SQL seed空间/任务或READY。安全初建PV成功/PVC503后的下一轮补齐；扩容前后目标/观测等待/Retain/个人路径与文件保留。带旧claimRef UID、外来owner或source不能被自动认领。中央新增目标可直接复用：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-runtime-lifecycle.py --runtime-ref <W3新ref>
```

此入口只验证Controller阶段，不代表真实Kubernetes/CSI接受所有更新；检查生产配置的静态PV/PVC/存储类限制并如实列现场项。不用人工删除PV后重建替代自动恢复；W5旧半创建fixture带claimRef UID与真实初建不同，务必区分。

工具：Go `/home/jay1an/coder/tools/go/bin/go`，Terraform `/home/jay1an/coder/target-r9f/release-20261116T134342/runtime-pack/bin/terraform`。测试PG若已停，用缓存 `/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin` 和动态库同包 `usr/lib/x86_64-linux-gnu`，在你本次0700新目录建独立回环合成PG，不打开旧库。先检查55432占用，自己的随机库finally DROP，自己的PG最终停止；不要因服务停着把上述可本机完成目标省略，也不需用户sudo。

交 `docs/reports/W5-R16N.md` 和可复现QA/入口：逐项实际来源ref/输入/调用/状态与文件断言，标明通过/具体失败阻断/未执行。原R16M的两用户和协议有限证据可引用，不重跑旧认证/Home/GPU/SHA，不再以报告已交代替当前完整范围。若本轮仍有遗漏，明确无法执行的具体原因和已经完成的准备，不写整体通过。

只自有临时文件/随机PG/fake内核Kube，禁止root/SSH/kubectl（含只读）、真实库/Secret/实际/data/用户工作区/下载/导入/网关/部署/自动消息/新worker。只/data计算SSD保系统盘/Home/旧数据，真实硬配额/NFS/跨节点/浏览器为后续联合窗口。
