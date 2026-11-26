# R23：用户网页反馈已定位，a2已恢复，界面交原三worker

2026-11-26，新加坡时间。用户实际开始使用后反馈申请409、a2离线、工作区缺规格、Home/备份语义和未知字段。没有把上轮已通过的停止状态当作现状；本次查询确认a1/a2已由用户启动，占满2vCPU/4Gi/2workspace，均各1CPU/2Gi。

## 已确认原因与现场修复

1. a1为新e4438569…，Agent connected；a2仍旧e40be3c5…、outdated=true、Agent timeout，Pod和Coder build都成功，故不是计算Pod启动失败，而是旧网关使连接失败。向用户说明仅更新a2需重启后，用户回复“请你继续工作”；统筹据此通过普通r22a会话正常停止a2、等待占用释放后以新版本及原参数启动，Agent实际connected。a1的build ID/Pod UID未变，个人盘同一PVC UID。**两者留运行给用户，不执行试验结束的全stop。** plan/result在target/review-r23-ui，脚本operator/update_review_a2.py仅这一次审阅更新，不应盲目再跑。
2. CPU直接可用，现有POST /requests专用于审批开通。已复现409的真实body：`details.reason=approval_not_required`，message为current tier already allows this pool；请求列表前后相同，没有新增申请或改额度。用户原请求编号无日志匹配，未冒称定位了同一服务日志。前端把准确业务原因折成“对象状态变化”，且仍给直接可用池显示审批表单，是UX错误。另2CPU/8Gi确超r22a总内存4Gi，当前剩余CPU/RAM均零；停止别的实例只能释放占用，不能把总4Gi变8Gi。
3. public workspace DTO确实无规格字段。实际官方参数两者都是cpu=1/memory=2，应该逐卡展示而非套账号总额度；要补兼容只读字段。
4. Home API已返回backend.kind/enforce=longhorn，UI枚举只识别旧quota类型，所以显示“未知”。used_bytes目前null，确实没有个人盘文件系统用量采集，不能用0或Longhorn物理actualSize伪装。
5. 备份早已是当前Home PVC对应整个Longhorn Volume的快照/增量块备份到新NAS。最新正常用户任务2c492bbe…实际READY，source_snapshot_at=2026-11-26T08:18:33Z、completed_at=08:19:06Z；设置last_success_at正确。页面只从active读时间，完成时active=null导致“快照时刻—”；固定live_file_copy文案也过时。Home目录是个人数据盘挂载位置，不需要并排两套个人存储；操作系统镜像/内存不属于个人盘备份。

## 后续实现及顺序

共用 `contracts/R23-PORTAL-PERSONAL-DISK.md`；只沿用原W2/W3/W4，三份提示词可同时发送，见 `docs/coordination/workers/ROUND23-USER-REVIEW.md`。W2先交工作区/磁盘可选DTO，W4按固定契约先做兼容UI，再接W2；W3加低开销statvfs Agent metadata及真实新源码模板包，统筹在两者齐后发布/验证。W1/W5无本轮新任务，不新worker/全矩阵/SHA流程。

普通用户视图统一“个人磁盘”，显示容量/真实用量条/状态和最新成功整盘备份；无数据写“暂未采集”，过期用量有独立采集时间，别把配置updated_at当采集时间。保留内部Home API、现有硬限额/审批和数据。worker无现场写，不能重启用户工作区或自动提高额度。UI功能尚未实现/部署，本轮只做定位、a2恢复、共享契约和提示词。
