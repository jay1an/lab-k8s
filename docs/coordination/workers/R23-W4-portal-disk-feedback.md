# 原 W4：申请入口、工作区规格与个人磁盘中文界面

沿原工作树/分支 `10424fe`，不新worker。读中央 `contracts/R23-PORTAL-PERSONAL-DISK.md`，同步最新相关Portal业务基线后只改web/lab-portal与自己的报告，不覆盖W2/W3/中央操作器。不sudo/SSH/真实API/Secret/集群、部署或下载。W2/W3同时开发，固定可选DTO使你现在即可做UI，W2小提交后再接真实shape。

1. **CPU无需审批仍提交409**：直接可用池不再进入开通审批POST。显示账号总预算/当前占用/剩余，安全入口去工作区；当前r22a总2vCPU/4Gi、两workspace各1/2Gi已占满，而申请2/8Gi超总额，解释管理员提额与释放占用的区别。只精确映射ApiError.details.reason=approval_not_required，未知409保留通用处理、重复申请回放保留，不能把409统一当成功。申请提额若尚无专用流程，明确联系管理员，别伪造审批或把pool Grant当预算提升。
2. **每工作区规格**：显示W2 spec.cpu_millicores/memory_bytes转vCPU/GiB；标“配置规格/已分配”，不是实时用量。无证据明确未知，不从账号总额套值。旧模板+连接离线给可操作更新提示/安全官方入口；旧模板但连接正常不降级为故障，不擅自重启。
3. **一个个人磁盘视图**：普通用户标题“个人磁盘”，不再重复Home/SSD两套或重复设定/实际上限；展示容量、真实已用/可用条、状态/采集时间，未知写“暂未采集”，stale标上次时间，不能0填。Home只是挂载位置的简短解释。longhorn后端不再显示未知配额类型；管理员配置/扩容中差值仍保留必要信息。

Home.updated_at 是配置/状态更新时间，不可拿它当磁盘用量观测时间；用量只按disk_usage.observed_at判断新旧，避免配置稳定却一直报过期。
4. **整盘NAS备份**：标题/说明按Longhorn整卷快照增量备份，删除固定live_file_copy旧文案；task取active ?? latest，修已完成后明明有source_snapshot_at却显示空。created_at写提交时间，别冒充开始；状态全中文。仅手动与自动开关一致，不承诺未验收的自动周期触发。

小回归覆盖直接池不POST/具体409及未知409、两workspace各自规格、旧版连接提示、longhorn/fresh/stale/无采集、latest READY时间/手动频率及失败不改成功时间。保留中文响应式与原用户隔离。无需重跑全套历史截图/合同SHA；交可构建前端与 `docs/reports/W4-R23.md`，注明未部署。W1/W5本轮无新任务。
