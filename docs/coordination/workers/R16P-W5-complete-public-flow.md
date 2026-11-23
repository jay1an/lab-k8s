# 原 W5：完成剩余两条全流程及增量回归

本轮报告已读取并完成统筹关键抽查，见 [验收记录](../../reports/COORDINATOR-R16P-REVIEW.md)。后续转 [R17安装包验收](R17-W5-package-acceptance.md)，须等W1/W3两包齐再启动；旧功能矩阵不重复。

继续原工作位置/QA，不新worker/分支/工作树，不改产品。中央 `/home/jay1an/coder/development`，读 `docs/reports/COORDINATOR-R16N-REVIEW.md` 和 `docs/coordination/workers/ROUND16P-FINAL-GAPS.md`。你本轮真实helper/离线模板及续租向前延长进展接受，不重复旧8项或旧3缺陷。

固定 W1 `2817c38`、W2当前 `f8e0a49`、W3当前 `458bf79`。下面A/B/C不依赖调度SQL修复，**现在执行，不等待W2/W3**：

A. **公开API双用户Controller全链**。两个受保护统一身份可fixture登记，但SSD空间/任务通过真实管理员API生成，容量32/48MiB，UID/project不同。原生Client/Runner完成backend，实际Controller从Policy读取DesiredState→fake Kube首次创建/异步Bound→真实binding回Policy→两个空间READY。不要SQL登记PENDING空间/任务；不能把旧seed_controller.sql链称为公开API端到端。复用已完成的真实Policy进程/Controller适配器，更换建立SSD的步骤即可，报告实际调用与两个owner完整状态。

B. **本人两个workspace与保留**。复用实际admit/helper和现有workspace生命周期fixture，构造两个同owner工作区共用空间，实际运行/stop/delete其中一个的完整observation/scan/释放流程后断言：另一个workspace仍关联原SSD，Home/SSD/PV/PVC/备份标识及临时文件保留。不能仅引用源码设计，也不因“尚未构造scan”就省略。可参考当前Policy `internal/httpapi/api_test.go:TestSameUserTwoWorkspacesAndSpecUpdate` 的两工作区admit，以及 `r15h_http_test.go`、`coordinator_r15h_review_test.go` 和本工作树现有Runtime生命周期集成中的完整观测/释放协议；选择实际有资源的正常释放路径，不把从未创建的SQL seed reservation冒充运行后停止。fake Coder/Kube明确即可，不需要真实集群或用户验收workspace。

C. 补一条 `enable_ssd=false` 的实际旧CPU模板/准入兼容；已有真实helper正例不重写。未Ready负例直接在公开API生成后、backend未完成阶段测试，或复用实际配置变化，不用SQL篡改READY空间；实际helper到模板保护的结果对齐。

D. W2新ref到后复用中央 `--suite scheduler` 合验查询/真实loop/关闭后不再自动生成/单活动任务；不再重复旧租约时间固定的测试。W3新ref到后验证最终新SSD PV/PVC/class渲染一致、原实际Controller两用户/恢复/增长路径不回退，真实Kubernetes/CSI能力标现场项。

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --suite scheduler --storage-ref 2817c38 --policy-ref <W2新ref> --runtime-ref <W3新ref>
```

测试PG可能已停，缓存PG16 bin `/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin` 和动态库同包 `usr/lib/x86_64-linux-gnu` 已给出，可在自有新0700目录建独立回环实例，随机库finally DROP，自己的PG最终停止。Go/Terraform/provider沿用现有缓存，无需新下载/用户sudo。

交 `docs/reports/W5-R16P.md` 和可复现实验入口，按最终ref重整报告，A/B/C各自实际API/对象/文件断言，D等小ref后结果；通过/具体产品阻断/未执行清楚分开。有缺陷继续其它独立项，不以一处调度故障替代A/B未执行，也不将“没有写fixture”当外部阻塞。不要直接写整体完成/可部署。

只本机合成/临时文件/明确fake Kube/quota/NFS与自有随机PG，无root/SSH/kubectl（含只读现场）/真实库/Secret/实际/data/用户工作区/下载/导入/网关/部署/自动消息/新worker。/data计算SSD限定、系统盘/Home/旧数据保留。
