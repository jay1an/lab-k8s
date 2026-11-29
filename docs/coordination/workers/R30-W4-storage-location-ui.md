# 原W4 R30：个人磁盘真实后端、数据节点及采样状态

沿用原树/分支。读docs/coordination/DISK-OBSERVATION-R30.md。R29已上线，不重做主题/旧SSD移除。
用户当前看的是r8-admin旧控制节点NFS100Gi，无workspace/采样，不能假装它也已迁到Longhorn。

只改Portal个人磁盘/管理员同一HomeCard及目标测试。使用W2正式响应；可先按总计划fixture并行做。
显示存储类型、数据所在节点及盘位置、位置观测时间；单副本示例lab-t4-01 /data/longhorn，
NFS示例lab-control-01 /data。多副本列多个实际节点，旧/未知位置明确标注。不得用workspace node
或volume挂载节点替代副本位置。不能硬编码真实节点/IP，不让用户填写路径或增加第二个SSD配置区。

沿用有效disk_usage的bar和采样时间。旧NFS内核项目配额读数按W2明确语义展示used/实际上限，
来源与采样时间单列；未知、真实0、旧样本有区别，不能用标称容量推造文件系统available，
不能把后台物理占用/快照当个人文件用量。没有记录时说明“尚无有效用量记录”，不暗示盘坏或0。
采样时间不能使用Home.updated_at，停止后可显示旧有效样本/过期而非刷新续期。
容量维护与备份入口保持；当前数据位置与NAS备份位置不能混淆；不自动迁移/扩容/启动工作区。

定向测试：旧NFS/Longhorn单副本/多副本、位置未知或过期、无用量/真实0、quota与filesystem来源、
成员与管理员页面一致、无旧独立SSD请求，窄屏局部截图1张即可。不整站重拍或完整历史矩阵。
提交与docs/reports/W4-R30.md。保留未跟踪旧测试；不改W1/W2/W3代码，不部署/改真实数据。
可以和W1/W2同时启动，用fixture先做；最终接口联调等W2消费W1完成。不新worker/自动消息。
