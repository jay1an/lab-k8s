# 原W3：复用旧模板与缓存，准备最小CPU工作区

沿用原树/分支，安全合入 `coordination-round13-start-v1`。读 `docs/coordination/REVIEW-R13.md` 及脱敏快照，不新worker、不读live私有凭据、不集群/真实Coder写。

新候选Coder无模板、工作区0；Home/Runtime准入尚未接。旧10份source.tar仍在snapshot/templates，CPU、VS Code Web、JupyterLab镜像已缓存两节点。当前 `deploy/coder-pilot/workspace/main.tf` 已有Policy gate及官方Agent/应用脚本，优先在它上适配，不重写或联网重新下载一套。保存旧模板归档、镜像和旧个人数据。

1. 旧目录的variables.json/version.json也在；统筹已核对三份workspace_image在两节点缓存精确存在，见脱敏快照confirmed_legacy_template_profiles。盘点旧CPU/VS Code/JupyterLab模板可复用部分，复用启动脚本和缓存镜像，核对具体镜像引用、架构及具备的工具。不能把CUDA base等同带全部IDE的工作区镜像，也不把两个cache digest猜成同一含义。
2. 本地 `/data/lab-candidate-r8/runtime-pack` 有Terraform/helper及三个provider（2.20.0/2.38.0/2.3.4）。旧锁记录不全适配Linux；统筹QA副本已用filesystem mirror补齐linux_amd64并离线init/validate成功，见中央 `target/review-r13/template-offline/`。采用正确的平台锁记录，不删校验、不让Terraform回源下载。
3. 以两个已核验UUID准备namespace/owner作用域、零启动额度与Runtime fail-closed准入步骤，复用此前限定两账号的计划。与W1约定namespace/owner/Home引用；用户DB预算已改24CPU/64GiB/100GiB等，不能重新seed为0；namespace初始安全额度与用户预算是两回事。
4. 准备官方API导入/登记模板、固定版本白名单、helper内部接线、成员ACL及CPU小规格（如2CPU/4GiB/0GPU）的执行顺序。先验证Home和准入，再向成员发布可用模板。旧personal_homes UUID/PVC/旧provisioner凭据不可直接复制到新候选；管理/RO/供给凭据分开，用Secret引用。
5. 交能执行的最小联合步骤与保数据回退：namespace→Home→模板发布→一次CPU创建/停止/重建→同一Home保留→终端/IDE。复用已有镜像/运行包；缺digest/Secret/真实输入时明确阻塞，不填示例值。公共卷未绑定时不能跨namespace偷用旧PVC；最小CPU阶段可明确暂不挂公共卷/关闭Scratch和GPU。

本轮准备具体渲染产物/导入入口及针对性本机验证，不apply/server-dry-run、不开真实模板、不创建工作区、不改网关/NFS，不恢复旧Coder。W1并行准备存储，W4处理刷新；W2暂不重派。交短报告 `docs/reports/W3-R13.md`，不整包SHA或重做旧R8全套矩阵。
