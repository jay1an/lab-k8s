# 原W3：先身份继承小修，再真正接/work

沿用c5be8c8原分支。原SSD3目标过，CPU无SSD保持；只做新SSD续接，不重做Jupyter/GPU旧修复。

**两compute事实已到**：读 `docs/coordination/SSD-COMPUTE-FACTS-R16.md`。/work的源仅允许对应/data SSD受控目录，系统盘不入池；不能用目录存在替代源挂载/UUID核验。eno1均千兆，不按Calico10000声明万兆或本地SSD性能；quota/NFS未证实，网络候选不等于现场可用。依赖及继续实现顺序不变。

1. 中央 `scripts/review/fixtures/r16-inherited-identity_test.go.txt` 复现：Pod已经有登记UID/GID/NonRoot，container省略这三项继承时却返回3条违规。按Kubernetes有效身份处理Pod继承与容器覆盖；未显式覆盖应继承，恶意覆盖/缺失最终身份拒绝。使用真实模板安全上下文形状，不为了测试迫使所有容器重复字段或放松匹配。
2. 内部契约由W2先小提交，等该样例后立即补desired-state/Controller/模板/helper消费者，不等其全后端或宿主。你报告提出的ssd字段可作为双方起点；无SSD和旧CPU仍兼容，不用公开浏览器接口代替可信字段。
3. 实际/work挂载采用本owner受控NFS PVC，源在A、计算可在B；不添加local PV源节点affinity或workspace独占，不把用户参数当路径。PVC/PV Retain，停止/删除workspace不删空间。依赖gate必须在创建工作负载前成立，不能孤立守卫失败后仍先建Pod。
4. 补节点CSI NFS路径与普通Pod直RPC拒绝的网络候选清单，不开整网/hostNetwork。真实网络/NAT/同节点例外由统筹联合验，不拿YAML存在当已隔离。未Ready/源不可达明确不可用，不回退空目录。
5. 真实helper输出→Terraform计划→最终PodSpec/准入小联合：继承正例、容器/init/ephemeral覆盖拒绝、同人两workspace共享、错owner/PVC/无Ready/inline NFS拒绝。Scratch>0新增至少一个可归因目标，必要时用expect_failures列出所有相关前置条件，不因其它守卫同时失败就完全跳过；0与/tmp兼容。

交 `docs/reports/W3-R16F.md`，身份小修先给，内部契约一到继续接线，不以列输入缺口结束整轮。无root/SSH/kubectl/真实数据/现场写/新worker或自动消息。
