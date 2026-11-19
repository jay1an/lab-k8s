# 原W3：修守卫顺序，消费真实SSD生产者

继续1227290，身份继承/原SSD准入与4个模板目标接受，不重开Jupyter/GPU/CPU旧功能。读`COORDINATOR-R16F-REVIEW.md`、`ROUND16G-SSD-FLOW.md`。

1. **先小修Terraform依赖**：实际graph里workspace Deployment没有到ssd_binding的依赖，孤立守卫失败不能保证先于工作负载。补明确depends_on或等效的真实依赖，依赖链在工作负载之前成立；保留enable_ssd=false与旧CPU兼容，不因补guard让无SSD用户必需SSD。中央`r16f-ssd-guard-dependency.py`现失败，修后过；4个既有模板目标保持。
2. W2先交真实内部SSD契约小ref，你完成desired-state decoding→Controller资源协调→Decision SSD约束和实际模板/helper消费者，不等其整轮scheduler/UI/现场NFS。task/UID/project/claim必须来自可信登记；目前结构存在但没有生产者/接线，不能以fixture输出再次宣布贯通。
3. 使用本owner Retain PVC挂/work，源节点A和Pod节点B不强绑，不设置单workspace独占；同人多workspace不重复分配空间，stop/delete不删个人空间。无Ready/PVC绑定/实际身份一致证据时拒绝，不回退emptyDir/任意hostPath。
4. 联合目标要从**真实W2 admit→真实lab-policy-helper输出**开始，再到Terraform/最终PodSpec/准入；保留合法Pod继承及容器/init/ephemeral恶意覆盖拒绝。W2缺字段时指出具体字段并完成其它实现，不改成成员可填路径/UID。
5. 交节点/CSI NFS与普通Pod直RPC拒绝的具体候选清单/验证方法，限定/data SSD源，control Home不入新池；实际同节点/NAT/网络仍联合待验，不把仅YAML/准入禁inline NFS当网络隔离通过。

交`docs/reports/W3-R16G.md`，先依赖小ref再真实消费者证据。无root/SSH/kubectl/真实数据/发布/导入/新worker或自动消息；不操作用户验收workspace。
