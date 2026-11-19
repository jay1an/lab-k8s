# 原W3：按SSD契约接跨节点挂载、身份和网络

**等W2交R16契约小提交后启动本任务**，不等其全部后端或W1宿主部署。沿用原worktree/分支c804bbc，保留旧Jupyter/CPU/GPU交付，不重做已过任务。

1. 读中央SSD方案、W2增量契约与实际样例。SSD文件在A，A/B本人多个workspace经受控NFS PVC挂/work；不能用带A nodeAffinity的local PV把B工作区锁回A，不要求A的另一个workspace停止，不迁移整盘。
2. SSD启用走新受控模板版本/配置，只有已登记Ready空间可挂，当前用户验收workspace/旧模板不动。PVC/PV Retain，stop/delete workspace只解除挂载，不删个人盘。Home/NSS/CA/Agent原链保持。
3. 服务端owner→空间→namespace/claim/PV/NFS后端一致性；最终准入验证实际Pod/所有容器覆盖后的UID/GID及可提权/辅助组等字段与可信身份匹配，不能仅“非root”就通过；只白名单本owner claim，拒绝任意inline NFS、hostPath、伪造别人PVC/路径。不要给用户Kube/宿主挂载权限。
4. NFS由节点kubelet/CSI访问服务，普通Pod直发NFS RPC保持拒绝；同时保证正常文件IO可用。节点来源/NAT/同节点例外影响要在联合验收列明确，不能把仅有NetworkPolicy YAML当真实隔离证明。服务端只信受控节点来源；不为此开整网或hostNetwork。
5. SSD节点故障/未就绪/配置错误明确报不可用，不回退emptyDir/不限额目录；不把NAS备份当自动接管。数据存放节点与Pod计算节点分开显示/登记，多workspace共享同一份容量。
6. Scratch新业务卷/选择项本轮不启用，参数>0拒绝，兼容0与原必要ephemeral-storage和/tmp；不删历史文件或弱化原安全规则。
7. 目标测试：实际helper/JSON→Terraform计划→PodSpec→准入消费者；本人A/B共享正例、错owner/PVC/UID/容器覆盖/inline NFS拒绝、无Ready拒绝、旧CPU无SSD兼容。真实跨节点挂载/EDQUOT/网络负例属于统筹联合，不自行执行或冒称通过。

交 `docs/reports/W3-R16.md`，渲染/后端输入缺口明确，不等真实SSD装好才写代码。只改Runtime/模板/相关候选和自身报告；无root/SSH/kubectl/真实凭据/现场写/新worker或自动消息。
