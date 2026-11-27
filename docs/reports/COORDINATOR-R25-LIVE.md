# R25服务已上线，首次真实用量仍待启动工作区

2026-11-27。用户完成两个镜像导入后，统筹完成备份、Policy/Portal发布与实际HTTPS检查。
所有worker本轮关闭，不新增任务。

## 发布与保护

- 更新前取得90974 bytes的Policy一致性custom dump，匹配PG工具目录核验通过，文件0600。
  备份适配器缺少PIPE常量的问题已修正；第一次在执行dump前停止，仅清掉本次创建的空文件，
  没有覆盖旧备份或在失败时继续部署。
- Policy与Portal两个新Deployment均updated/available=1，运行镜像与准备包一致。
  Policy正常启动迁移0025；真实只读SQL确认home_disk_observations表存在，当前0行。
- 全部20份PVC UID/spec保持。三个测试工作区仍stopped，未调用启动/停止/更新/删除。
  两用户Longhorn个人盘READY，实际容量仍分别1GiB、2GiB。
- Runtime、Coder后端/中文静态资产、网关、证书、NAS、个人文件、预算及兼容路由未改。

## 线上验证

- `/lab/`返回新正式HTML；实际引用JS/CSS与包内文件一致，metadata为production、fixture=false、
  dirty=false，来源c43df49。新资产为index-DGYFLpsD.js及index-cB34aMqP.css。
- 匿名Policy `/me` 401；两名普通成员各用新的正常HTTPS OIDC会话，Coder/Policy UUID及角色一致。
  只退出测试自己的新会话，没有注销用户原有会话。
- 两人的`/me/home`均200/READY，耗时约0.086/0.056秒。当前disk_usage为unavailable/null，
  与真实观测表0行一致，不填假0或以Longhorn后端占用代替文件系统用量。
- r22a最近NAS整盘备份仍READY，成功时间2026-11-27T05:26:36Z；未创建新备份或改自动设置。
- 官方Coder后端仍v2.38.7；本轮不重复旧终端/IDE/存储矩阵。

配色候选截图与样式检查已在W5通过；本轮确认生产实际新资产已提供，**未执行生产浏览器视觉
自动化**。请用户强制刷新验收资源汇总、节点CPU/内存/GPU卡、连接面板。

## 首份磁盘用量

两名成员的工作区目前均停止且使用旧模板，从未产生新personal_disk_usage_v1观测。
保存最后用量的后端已上线，但不存在历史值可展示，不能把本次发布写成首采集已完成。

已再次向用户提出具体操作选择：用新活动模板e283…启动r22-home-a2，保持原1vCPU/2GiB/
无GPU、个人盘不变、a1不动，采集后保留a2运行。尚未收到明确选择，因此未执行。
用户选择启动后，统筹需核当前停止状态/build/模板/原参数与PVC，再通过普通成员官方Coder
启动；验证Agent真实metadata→Policy fresh数值→数据库行，再验证后续stale回退。
**不能为验证缓存自行停止用户刚启动的实例**；真实停止/删除保持单独明确范围。

证据：`target/prepare-portal-r25/checks/published.json`、
`evidence/{backup-verified,public-live,member-live,migration-live,live-checks}.json`。
`.kube/`及所有未提交W5报告保留。
