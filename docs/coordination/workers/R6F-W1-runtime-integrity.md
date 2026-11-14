# 给W1：完整运行包与数据保全修订

你继续W1，不开新worker。基线 `coordination-round6-review-v1`，先读
`docs/coordination/workers/ROUND6-FIXES.md`、`docs/reports/COORDINATOR-R6.md`与AGENTS。
在原干净工作树建立 `worker/w1-round6-fixes`。实现范围：`deploy/platform/`、
`deploy/candidate-artifacts/`、本轮已由你新增的存储联合说明，必要Storage修复；不改他人模块。

本次不通过的实际复现：candidate接受`/bin/true`；包无helper；mirror与W3挂载不同；
provider改0644及改terraformrc后verify仍0；Dockerfile校验不存在的路径。旧README仍推荐定制Coder。

请交付：

1. 按共同协议选择官方Coder镜像+只读运行包PVC；运行包包含真实linux/amd64 Terraform、
   全部所需coder/kubernetes/external provider、真实`lab-policy-helper`及一致terraformrc。
   不用stub代替发布产物。普通用户从共同ref实际构建helper以及Policy/Runtime/Resources二进制，
   记录精确源码ref、工具版本、架构、文件SHA、执行位。没有镜像builder可明确未构建镜像，
   但不要把这些普通构建继续留给统筹。保持原始Coder成品，不编译上游fork。
2. candidate准入依据固定官方完整SHA/来源清单，不能只搜索前4MiB字符串。非Coder ELF、
   定制Coder、未知hash/错误架构均拒绝。区分未验证来源与official，不能按文件名一概标official。
3. 完整性覆盖所有运行文件和配置、必需文件集合、执行位、manifest与路径；provider不可执行、
   helper缺失、改terraformrc、缺/新增未登记文件均不应误报成功。输出不覆盖现有包，不跟随越界链接。
4. 修正保留的Dockerfile COPY/校验相对路径，让实际执行校验能找到文件；旧恢复镜像材料与候选
   材料明确区分。运行包读取权限与UID1000/只读PVC一致，不依赖手工填emptyDir。
   交同namespace静态Retain PVC/输入与准备说明，无StorageClass也可审阅，但不要apply。
5. 实际用生成包离线init+validate可信模板，并运行helper最小回环用例，证明PATH、镜像目录、
   执行位有效。不能用另外一份外部mirror成功代替候选包本身可用。
6. Coder数据库恢复核验补不可变用户/工作区/模板/版本/构建/文件ID及关联、关键状态/密码哈希保全
   的比较，输出仅数量/差异定位/摘要，不输出凭据或真实行。合成隔离库构造“行数相同但ID、
   template/build关联或hash变化”并确认拒绝；真实PG18.6备份/恢复仍不执行。
7. 修订JOINT-OPS，不把“行数一样就可切换”当成功；保持旧emptyDir Pod与新旧持久卷，
   不通过删除Namespace/PVC或重启旧Pod回滚。给出新目录、角色/Secret引用、备份恢复步骤和停止条件。

复现入口：统筹 `scripts/review/r6-candidate-probes.py --section pack`。
实际发布包可写忽略target或新的用户临时目录，不入Git。产物source_ref应指提交代码的精确ref；
报告`docs/reports/W1-R6F.md`写命令/结果、文件清单、已构建与未构建、待联合项。
root/集群写/server dry-run/宿主socket/导入/真实数据恢复继续禁止，4190及旧资产保留。
