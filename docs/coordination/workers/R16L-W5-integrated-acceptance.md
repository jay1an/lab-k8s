# 原 W5：现在开始 SSD 完整流程验收

本轮已交部分报告，后续按 [R16M 补验提示词](R16M-W5-complete-lifecycle.md) 继续未执行范围，原任务目标保留。统筹已 [独立复现三缺陷](../../reports/COORDINATOR-R16L-REVIEW.md)，无需只用旧ref再次报告同样三项。

继续原 W5 工作树与分支，不新开 worker/分支，不改产品。中央目录是 `/home/jay1an/coder/development`。先读：

- `docs/reports/COORDINATOR-R16K-REVIEW.md`
- `docs/coordination/SSD-TASK-WIRE-R16H.md`
- `docs/coordination/SSD-COMPUTE-FACTS-R16.md`

**前置已满足，现在可以执行，不再等待 W2 新报告。** 固定 W1 `682138579df019700d8b9f19aedc9292ee7687cc`、W2 `76cc61ec88f8f31e6106471ecd87094346461923`（产品 `b5e980b`）、W3 `8e8cc05716483269e4fb78d38977b333ed109772`。用 git archive/指定提交归档组合代码，不改他们的工作树，不用自己旧副本替代。W4 现有页面代码本轮不返工。

统筹已跑共同入口，client2/2、真实接收目标6/6通过，证据 `/home/jay1an/coder/development/target/review-ssd-native/run-813afeeb/`。不必重写或重复整批同样目标；下面验尚未覆盖的实际业务。实际 API 创建任务并由原生 Client/Runner/Executor、Runtime Controller 消费，禁止 SQL seed 空间 READY、改 outgoing body 凑接收器、手写假成功 HTTP 代替实际 handler。

1. **完整 Controller 和两用户。** 两个已统一登记身份的用户配置不同小容量，真正 Client 处理各自任务，先 backend_ready/PROVISIONING，再实际 Controller 读取 fake Kubernetes 的 PV/PVC 观察并调用原 Client，最后双 flag/READY，配置 revision 不因观测增加。个人路径/UID/GID/project/namespace/claim/PV 关联相符。fake Kube 应模拟初次无对象→创建→Pending→Bound、PV 或 PVC 单边创建失败→重试，以及扩容后的容量更新；保留 Retain、本人多工作区共享，外来对象在写前拒绝。W3 旧负例已过，优先真实生命周期，勿只重复旧矩阵。
2. **实际备份与恢复。** 临时文件含普通文件、名为 manifest.json 的用户文件、子目录/空目录。走公开手动 sync → 实际任务/Runner → 发布代次 → 调实际 restore 恢复到新的空目录，比对目录和文件内容。连续同秒任务、失败后重试、重启/失租不发布、关闭自动同步、手动与调度重叠只有一个活动任务，做有意义目标。失败保留最近成功备份和时间，工作盘不随同步失败变为不可用；不要只确认存在一个代次目录。
3. **同步时间和任务元数据。** 以生产者完成时间早于服务端接收时间的合法场景检查：task 保存 generation/mode/source_snapshot_at/completed_at/files/bytes；公开最近成功时间应反映确认发布的完成时间。注入可控时钟或延迟响应，不能给任务构造“创建之前已完成”这种无效时间线。当前源码 last_success_at 仍写接收 now，统筹主路径时钟相等未覆盖此差异；用实际目标确认并定位。失败后值不变，重放不重复发布/改成功结果。
4. **实际多后端分派。** 组合两个受保护合成 backend/node，给各自注册个人身份及待执行任务。W2 已支持可选 claim backend_id/node，但 W1 当前 `SSDClient.claim` 仍只发送 worker_id。原客户端循环是否会先租到别节点任务再报 EXECUTION_MISMATCH，需要用原生调用明确验证；另外单独验证 API 带合法范围时的过滤。区分两项，不以手工给 body 加字段代替客户端已接线。无权限用户不能指定可信执行范围；新 SSD 尚未上线，不以无范围任领的旧兼容当上线完成。
5. **实际准入消费者。** 只对新增 SSD 链：Decide/admit/helper/模板/Runtime 应使用同源个人卷、身份和 READY 状态。启用 SSD 而未 Ready 拒绝，无 SSD 的旧 CPU 兼容；本人两个 workspace 复用同空间，stop/delete 任一 workspace 不删个人 SSD/Home/备份。明确公开 DTO 能否让现有门户显示开通/同步/失败重试，前端不需要新造内部字段。

以上可在本机合成进程、临时目录、fake 内核/Kube 和自有随机 PG 进行；只使用现有缓存工具，无必要不下载。使用缓存 Go `/home/jay1an/coder/tools/go/bin/go`，Node `/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin`；随机库创建后 finally DROP，不扫前缀删库。中央共同 runner 已提供现成安全归档/DB helper 用法，可复用而不是因 PATH 或本机 handler/数据库可用性停工。

交 `docs/reports/W5-R16L.md` 和最小可复现 QA：写实际来源 ref/调用方法/状态前后/文件恢复结果/明确 fake 范围。通过、失败、未执行分别记，发现具体缺陷即定位责任方，不代改产品、不扩大到旧全量身份/Home/GPU/SHA。不要把“测试脚本 exit0”替代每项实际判据；有失败也如实完成其他独立项后报告。

不 root/SSH/kubectl（含只读现场查询）、真实库/Secret、实际 /data/用户工作区、导入/网关/部署/自动消息或新 worker。只有 /data 上核验的计算 SSD 可用于未来现场，系统盘排除；本机 fake 不能声称实盘 EDQUOT/NFS/跨节点/直 RPC 隔离通过。W5 报告后统筹验收再派定点修复或准备实盘，不直接让用户 sudo 试代码。
