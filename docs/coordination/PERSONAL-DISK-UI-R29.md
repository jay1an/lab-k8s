# R29：管理员存储页面统一为一份个人磁盘

2026-11-29，Asia/Singapore。用户询问为何同时显示“个人磁盘”和“与Home独立的SSD个人空间”。
沿用已确认的Longhorn/RWX个人Home方案，不新增存储架构或迁移任务。

## 最终语义

- 一位用户一份持久个人盘：Longhorn PVC，存储副本落计算节点/data/longhorn的数据SSD。
- 挂载为/home/<用户名>；同用户多个工作区RWX共享，各用户PVC和身份隔离。
- SSD是物理介质，Home是盘内挂载目录，不再让管理员另外开通“独立SSD空间”。
- NAS承担公共数据/模型/归档和整卷快照备份；不作为新个人Home的日常读写后端。
- 容量由管理员统一配置；当前扩容先停该用户所有工作区并等待额度释放，再扩同一PVC，
  等实际容量确认后恢复。停止/删除工作区不删除个人盘，按只扩不缩使用。
- 将来若要附加磁盘，再单独定义产品能力；本轮不复活旧独立SSD/NFS方案。

## 本轮实际核实

- 两试点Home已为Longhorn、READY，A1Gi/B2Gi。B唯一副本实际在t4-01的/data/longhorn，
  不是NAS也不是尚未开通的下方SSD空间。
- ssd_spaces为0。重复的SSD区来自AdminUserPage无条件渲染旧SSDSection；退出页面入口，
  不删除旧API/表/目录/卷或自动做任何迁移。
- 用户展示的任务fb2f9847…真实storage_tasks.status=READY；home保留历史provision_task_id。
  页面仅根据“有ID”拼出“正在进行”，是显示错误，不是任务卡住。
- 管理员GET该成员时home.disk_usage缺失，成员/me/home却有fresh观测，说明管理员详情漏接。
  不应称“从未采集”，也不能把缺字段填0。配置updated_at与用量observed_at必须区分。

## 页面目标

保留一份个人磁盘管理：目标/实际容量、状态、已有用量/可用量bar、用量采样时刻和配置时刻。
统一管理员Home容量等旧中文名；内部字段与接口路径保持兼容。备份作为个人盘的子功能，
沿用整卷快照到NAS及真实成功时间，不在本轮新增备份接口或改生命周期。
READY不再显示进行中任务；PROVISIONING才提示处理中，失败显示真实错误。

## 工作顺序

原W2接管理员详情的现有同卷用量缓存；原W4整理页面与状态文案，可同时开始。
W4先用fixture完成页面，最终与W2真实数据合流验收；不需要W1/W3/W5或新增worker。
统筹验收后再准备必要的Policy/Portal更新，不动现有盘、NAS、Longhorn或运行工作区。
现场只读证据target/review-r29-storage-ui/{current-state,admin-home,member-home,longhorn-backing}.json。
