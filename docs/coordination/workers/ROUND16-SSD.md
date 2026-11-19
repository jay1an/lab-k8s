# R16：SSD共享个人空间、可选NAS同步

> 本轮阶段交付已验收。后续请使用 [R16F续接提示词](ROUND16F-SSD-CONTINUE.md)，原五人可同步接任务；下文保留最初两批安排的历史记录。

用户已认可方向并要求开始派工，随后确认W5当前验收结束。**复用原W1/W2/W3/W4/W5，不新开worker，按下面两批发送。** 统筹负责合流、独立验收与后续现场包；用户联合执行root/磁盘/现网步骤。先看 [R15S终审](../../reports/COORDINATOR-R15S-REVIEW.md)：CUDA工具/静态范围接受，W2一处外部占用回归先小修。

先读 `docs/coordination/SSD-PERSONAL-VOLUMES-PROPOSAL.md`。业务目标：计算节点/data SSD按用户分配固定容量，同人多workspace跨节点NFS共享，不同用户隔离；容量逐用户设置、服务端硬限制；stop/delete保留个人空间。用户可选自动同步NAS、手动立即同步，显示上次成功时间。Scratch暂时关闭，Home/旧数据和已过CPU功能保留。

| 批次 | 发给谁 | 立即做什么 | 真正依赖 |
| --- | --- | --- | --- |
| 1，现在三份可同时发 | [原W1](R16-W1-storage-executor.md)、[原W2](R16-W2-policy-contract.md)、[原W5](R16-W5-ssd-qa.md) | W1盘点脚本/硬配额与安全备份执行；W2先修旧外部占用回归再交SSD小契约；W5先复核旧回归、准备新SSD用例 | W1基础模块不等契约；W5修复验收等W2小ref，不等整个SSD后端 |
| 2，W2交契约小提交后同时发 | [原W3](R16-W3-mount-identity.md)、[原W4](R16-W4-ssd-portal.md) | 受控跨节点挂载/身份与网络；中文个人空间/管理员容量/同步页面 | 只需W2确切契约，不等W1真实SSD安装或W2全量实现；未接现场明确禁用/待配置 |

R15S基线保留：W1 ea6331f（CUDA制品）、W2 fcd7874/30c7fae、W3 c804bbc、W4 7a1d946；新功能沿用各自工作树/分支并独立提交，勿覆盖已交制品或修改旧QA期望。旧验收发现真bug先独立小修，统筹仍按原ref验。

目录分工：W1改storage服务/脚本/部署候选；W2改Policy/helper/新增contracts；W3改Runtime和workspace模板；W4改web/lab-portal；W5只独立QA不代修产品。跨模块契约由W2先交，W1提供后端事实，不各自发明UID或字段。

所有worker本轮只本机合成/自有随机PG（finally DROP）、非root测试；不读真实Secret/private/kubeconfig/用户文件，不SSH节点、不kubectl（含只读）、不安装服务/改配额特性/导入镜像/部署。W1交只读盘点脚本供统筹后续执行，缺真实宿主信息标unknown，不拿control盘冒充compute。先把实现与待执行步骤做成可验收结果，不申请sudo密码。

新增下载先缓存→可信大陆镜像→官方直连→最后Mac代理，仍单队列总5MB/s；不让本轮重复下载现成CUDA/工具或重做整包SHA、旧认证/Home矩阵。本轮无需新worker或自动消息。
