# 历史升级说明 R139 到 R270

保留当时的迁移依赖，不能用于当前发布。当前顺序见[发布手册](../../../../scripts/operations/releases/README.md)。

从 `r139` 升级的顺序为 `r181`（Policy）、`r182`（Runtime）、`r190`（Policy）、`r199`（Policy）、`r207`（Policy）、`r223`（Policy）、`r229`（Policy）、`r234`（Policy）、`r250`（Runtime）、`r256`（Runtime）、`r258`（Runtime）、`r259`（Policy）、`r269`（Policy）、`r270`（Runtime）。先用 `backend.py verify` 确认起点，只执行尚未完成的步骤。每步在 01 依次执行 `python3 -IBu scripts/operations/r71/backend.py check <目标>`、`stage <目标>`、`release <目标>`、`verify <目标>`。回退按同一条路径反向执行，每次只变一个服务。先核实没有进行中的训练或学生权限办理，保留工作区和持久卷。

Policy R207 用同一次数据库快照读取额度、授权和占用。临时增额只计实际借用的卡数，旧版总额授权仍按池计数。R199 使用合并查询读取成员列表。R207、R199 和 R190 共用数据库 0043，均可搭配门户 R204。回退到 R199 后，并发变更时的额度显示和临时授权明细可能重新出现偏差。

R223 先升级 Policy 并验证，再切门户。新的成员额度编辑器只向 `PATCH /admin/users/{id}/settings` 写有改动的字段，随请求携带详情中的设置版本。升级期间旧页面提交会返回冲突，请刷新页面并重新核对。回退时先退门户，随后按需回退 Policy 并刷新页面。两者在不同版本时成员设置可能暂时只读。不要把部分额度提交给旧的整表替换接口。

R229 沿用门户 R223 和数据库 0043。发布前后核对[磁盘归属](../../../operations/RUNBOOK.md#账号与磁盘归属异常)。它在已有的实验盘回执中保留原卷标识，撤权再开通时仍需核对原卷。若退回 R223，保留回执，暂缓实验盘恢复和个人盘迁移，直到重新启用归属校验。此次更新不需要重建个人盘或补发权限。

R234 更新 Policy 后再切门户 R235。两者共用[工作区规格用例](../../../../services/lab-policy/internal/model/testdata/workspace_sizes.json)，沿用 0043。先确认没有正在办理的训练和成员变更。验证门户列出的 CPU、内存与工作区提交规格一致。回退先恢复门户 R223，再退 Policy 至 R229。保留现有额度和回执。回退期间使用整 MiB 容量，避免旧版为小数 GiB 少计 1 字节。

R250 保留现有权限、备份和调和间隔。切换前用 `r79/consumer.py verify` 检查权限后台，`backend.py stage r250` 会验证网盘文件清单并记录对应的 Runtime 版本。切换后复查同一后台，核对 [Runtime 的读取规则](../../../../services/lab-runtime/README.md) 和命名空间、磁盘绑定。回退到 `r234` 时只更换 Runtime，沿用 R234 的 Policy。

R256 用现有 Runtime 上报[个人盘副本位置](../../../operations/RUNBOOK.md#个人盘副本位置过期)。`backend.py check r256` 先预演一对[只读授权](../../../../scripts/operations/r71/location_access.py)，`stage` 只在缺少时创建。授权只给 `lab-runtime-system` 的 `lab-runtime` 服务账号列举 `longhorn-system` 的 `replicas.longhorn.io`。同名对象配置不一致或存在其他绑定时停止。先核对再处理，不扩大全集群权限。切换后相隔一分钟核对两次 `labctl.py doctor`。回退先执行 `backend.py check r250`，按相邻步骤恢复 R250。回退后新位置停止更新，但原备份仍会执行。只有长期停用此功能且核实没有其他引用时，才清退这对专用 RoleBinding 和 Role。

R258 先更新训练运行器。R259 的 `stage` 会检查或创建专用的用量 ConfigMap。随后由原采样账号运行 `python3 -IBu scripts/operations/r75/schedule.py refresh` 更新程序，保留原有定时表。等待一轮，确认 [doctor 的已挂载盘计数](../../../operations/RUNBOOK.md#个人盘和实验盘用量)完整，再 `release r259` 与 `verify r259`。先验证网盘选择器和后端，再发布门户。操作记录见[训练与磁盘验收](../../../reports/COORDINATOR-R260-REVIEW.md)。

回退时先检查并回退门户，暂留新版选择器兼容旧标签页。退 Policy 前要确认新格式的任务已结束或由本人取消，含排队中的单脚本或公共库输入任务。回退到 `r258` 后，Policy 不再读取挂载用量，原工作区流量统计和数据盘仍可用。不要关停已有的采样或备份任务。

门户自 R191 起依赖从 Policy R190 开始支持的训练编号核对。先切换并验证 Policy，再切换门户。回退时优先只回退门户。旧版页面不能中止正在使用的授权。若必须退回旧版 Policy，请先暂停管理员撤销操作，避免旧版服务接受过期确认。
