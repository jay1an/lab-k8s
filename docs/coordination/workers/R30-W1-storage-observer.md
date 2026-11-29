# 原W1 R30：无工作区的旧NFS用量及真实存储位置观测

沿用原树/分支。先读中央docs/coordination/DISK-OBSERVATION-R30.md（中央38b9181后本轮计划提交）。
R29已经上线，不重做其管理员读接线/UI。r8-admin仍旧控制节点NFS项目配额100GiB且没有工作区，
现有Agent采样方案因此无值，不能为了显示读数要求用户先建工作区。

只改存储执行器/观测适配及相关部署草案、目标测试。复用已有可信quota-helper的只读查询与
registry owner/volume/project绑定，提供周期性读数；禁止重新配置Home、调quota、chown、挂盘、
扫描个人文件或sudo。真实执行留中央。查询异常不能get(...,0)假成功，时间属于实际采样。
只读查询与采样上报不得借用现有“任务成功/READY”写路径，不能以测量触发配置任务或更改Home状态。

给W2交最小producer：owner UUID、当前volume、measurement kind/source、实际used、原采样时间；
quota hardlimit/剩余和文件系统available必须注明真实语义，未知字段null。无工作区也能产生NFS样本。
W2负责正式接收契约；你可先用计划格式做adapter，最终传输等其接口。不读真实token或新增高权凭据。

同时提供Longhorn存储位置只读adapter：从已登记claim/PV/volume关联至真实replica node/disk；
不能把volume currentNodeID、workload node、share-manager node当副本。只观察本次登记的个人卷，
保留多副本列表/原观测时间，查询失败未知/过期。NFS位置从可信配置/registry确定，不猜IP。
只交所需最小RBAC草案，不授予exec、Secret、nodes/proxy或宿主访问。部署/凭据由中央统一集成。
若现有组件权限/目录边界无法支撑adapter，报告具体缺项，不自行扩大权限或改W2/W3/W4目录。

定向测试：NFS无Agent可读；真实0与查询失败区分；不同owner/project不串；旧卷样本不套新卷；
Longhorn replica node与attach node不同仍取对；多个副本；未知磁盘/上游失败不假位置。
不用真实集群/账号/Secret/个人文件/root或下载。提交源码、合成handoff及docs/reports/W1-R30.md。
与原W2/W4可同时开始，最终接收联调等W2契约；不新worker/自动消息/全矩阵/SHA审计。
