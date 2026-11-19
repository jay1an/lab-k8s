# 原W2：严格两阶段Ready与独立用户身份/容量

继续74e86a8/cd29b9c原分支。直接读：
`/home/jay1an/coder/development/docs/reports/COORDINATOR-R16H-REVIEW.md`
`/home/jay1an/coder/development/docs/coordination/SSD-TASK-WIRE-R16H.md`（2026-11-20补充）。

已有模块/旧五HTTP修复接受。本轮修真实执行路径，**不为未发布SSD旧测试保留无证据直接Ready捷径**；调整新SSD测试为正确流程，已发布CPU/Home/鉴权兼容保持。

1. backend_evidence改类型化JSON对象，按登记验证字段与实际读回；owner/revision等必填，不保留缺字段“旧回报兼容”。结构化对象即正式协议，不让W1双重JSON编码。先交typed report可运行小提交给W1/W3，随后继续下面所有项。
2. 真正实现：后端成功→backend_ready=true/PROVISIONING/配置revision不变；Runtime完整绑定证据确认→binding_ready=true、双标志才空间READY。当前源码仍无条件READY并revision++，与报告不一致，修store执行路径而非只报告。合法报告重放返回原结果、不重复写/改配置；旧代次/失租拒绝，sync不要求/覆盖effective。
3. 中央`r16h-policy-isolation_test.go.txt`两用户同UID10001/project100001已复现。**node/backend容量行与owner身份/本人目录分开**；UID/GID来自已有统一注册，project按filesystem+owner独立登记，同文件系统不能给不同owner相同quota project。源路径按登记的owner目录生成，与W1实际目录一致。不得靠每用户复制整节点capacity修补，physical节点预算仍只一份。缺独立身份应待配置/拒绝，不发共享身份任务。
4. 同fixture复现backend64MiB空间32→扩容96仍200：条件UPDATE必须查RowsAffected=1，失败整事务拒绝，旧desired/commit/task不变。并发/首次/扩容一致。现有用户空间承诺不随stop/delete释放；已用或不支持缩容明确拒绝。
5. binding-status接W3实际namespace/claim/pv、PV/PVC UID、claimRef、容量/driver/server/share/Retain/RWX证据，与登记和revision匹配，不只信ready=true。首次合法Bound登记实例，后续重放/错实例按受控维护规则；错误不改原数据。领取按登记node/backend分派，不能由A拿B任务后标FAILED。
6. sync单独保存backup_generation/consistency_mode/source_snapshot_at/completed_at/files/bytes，验证成功发布才更新时间，失败保旧且不禁工作盘/不变额度。持续运行调度的启停/幂等、lease续期、NAS不可用需有可执行目标，不止函数挂main。
7. 同源真实DesiredState/admit/helper/Decide输出完整owner/UID/claim/来源/Ready状态；Decide当前缺owner_id及ready/status，要过真正Runtime准入消费者。无SSD旧CPU兼容，不用模板fixture冒充生产者。

用随机PG＋实际HTTP复验结构化回报/两阶段、多用户身份/路径、扩容失败不留副作用，再与W1/W3跑原生回报→实际绑定→手动备份恢复；禁止在测试里把对象改字符串/手动改空间READY。交`docs/reports/W2-R16I.md`，给真实状态与字段证据及小ref。无真实库/root/SSH/kubectl/Secret/private/现场/下载/新worker/自动消息，随机库finally DROP。
