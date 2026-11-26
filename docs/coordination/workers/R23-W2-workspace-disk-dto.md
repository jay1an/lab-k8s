# 原 W2：工作区规格与个人磁盘只读数据

沿原工作树/分支，不新worker。先读中央 `contracts/R23-PORTAL-PERSONAL-DISK.md`（W3/W4共用）；以中央当前相关Policy实现为准，只改services/lab-policy及必要兼容接口说明/自己的报告，别覆盖中央操作器、W3/W4目录或未提交文件。不sudo/SSH/真实API/库/Secret/集群/用户文件，不加下载/构建镜像。

1. GET本人workspaces补契约中的可选spec/模板过期标识/版本ID。用官方latest build参数或严格对应当前build的绑定，可信CPU毫核/内存字节；不拿总预算当单workspace，不把旧spec套到新build，不同用户严格隔离。停止时仍可显示配置规格，不能误报仍占资源。
2. GET本人Home补可选disk_usage，读取本人当前workspace的官方Agent metadata `personal_disk_usage_v1`。按共享契约严格核owner/workspace/current Home volume与数值/采集时间，多工作区同盘取最新；fresh/stale/unavailable完整，来源失败不能拖垮Home READY/API。只用现有RO三scopes；不得加ALL、pods/exec、nodes/proxy、伪造0或用Longhorn physical actualSize替代逻辑用量。采集只用于展示。

必须由生产cmd真实注入当前RO客户端，不能只写测试fake provider；用真实入口+受控Coder HTTP fixture证明输出链。允许有界隔离缓存，无记录unavailable即可，不新增采集daemon/持久化体系。
3. 既有409已经精确返回details.reason=approval_not_required，无需为隐藏报错改为假成功或直接写预算/Grant；只确保新DTO保留结构化原因并给W4真实fixture。现有backup latest时间字段完整，不新增假started_at。

先交DTO小ref/真实shape给统筹，W4可尽早接线；metadata生产等W3，但可按固定契约并行实现。必要定向测试：最新build规格/停止配置/跨用户/未知规格，metadata正常、旧/错owner或volume、stale、坏数据/无key不破坏Home，不重跑整个PG/认证/存储旧矩阵。交 `docs/reports/W2-R23.md`，列已做与边界。现网a1/a2由用户运行，禁止worker停止或改额度。
