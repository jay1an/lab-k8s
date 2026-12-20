# R50 第十五轮 · 正式单账号 Cloud 验收

2026-12-21 SGT，仅 r44qaabf396。原工作区 lab-cpu-small stopped。当前绑定第 1 代，原 10 GiB RWX Retain 卷，Home 未变。Runtime 8b29c024 和 Policy ae4be608 正常。01 初始化输出、PVC UID、PV claimRef、CSI 句柄和独立记录一致。临时 bootstrap 与发布 RoleBinding 均已移除。

- exchange_ready.py --observe 使用回环临时转发和 storage 身份核对 Policy，提交原始验证结果。pending 到 ready，Policy 和 Runtime 回读一致。只在首次使用 --observe，此后默认只检查并预检部署。保留私有 target/r50-acceptance，禁止重新生成或提交。
- exchange_dav_live.py --apply 创建专属内网证书、Secret、两条网络策略、ClusterIP 和 DAV，未开放公网。仅签发一次，签发私钥未落盘，证书 2027-03-20 15:53:54 UTC 到期，未接自动轮换。两计算节点副本 running，共享管理器 Ready。实际 cloud-0 PHP 校验 TLS，正常、匿名、错误凭据、越界目录分别为 207、401、401、404。DAV 1/1，Cloud 4/4，两个已有学生工作区各 1/1。
- exchange_cloud_live.py --trial 安装受控后端和限定服务域名的 CA。全局 allow_local_remote_servers 保持关闭。首次 files:scan 暴露 Nextcloud DAV.php:164 对 CSV 代理排除项执行 implode 报错。通过 config/lab-exchange-proxy.config.php 将原四项转为数组，逐项回读，不增加全局地址，保留 OIDC 条件覆盖。首次挂载后立即请求曾报 503，日志为 scope is not allowed，现场 AppConfig 本地缓存 3 秒。先写入精确授权并等待 4 秒后挂载，两次真实 OIDC 均通过。这个等待不能作为撤权证明。
- 同一会话目录从 404 到 207，上传随机 65539 字节并完整读回，第二次由后端独立核对摘要，删除探针后后端 404。移除精确挂载与 scope 后原会话 404，授权列表空。每次试验均执行清退。原账号数据集、模型库及登录正常。回退时先确认挂载与 scope 已退，保留原卷与独立锚点。当前未回收后端凭据，未做整账号禁用测试。

## 常驻前尚待验收

- 正式身份同步、专用 Coder 停写凭据和撤销执行器未启用。不能借用管理员、builder 或过期回收令牌。测试的是移除 Cloud 目录，不能据此宣称自动撤权已完成。
- 正式模板版本信息可读，源文件 API 返回 404。未发布模板或启动工作区。须先验证专属模板及 helper、两端同时访问、停止和重新启动。
- 原卷 Longhorn v1 healthy，backupTargetName 为 default，未套用 Home 日备。stop_evidence.py 目前对 snapshot 也要求原卷停写，无法在 DAV 常驻时直接运行。集群有原生 Snapshot 和 Volume.cloneStatus，未安装 VolumeSnapshotClass。[W1](../coordination/workers/r50-exchange-15/W1.md) 负责独立快照克隆校验，统筹再以隔离卷核实现场来源、只读挂载、加密 NAS 备份和独立恢复。不可仅改状态字段或使用未加密的 NAS 中转。
