# 原 W2 R34J：迁移工具管理员来源

沿用原会话/分支，不新worker、不写现网。中央`/home/jay1an/coder/development`，产品基线`3324fb07ae0c3026cce2d3ae0319efb995d602db`。先读当前STATUS、W5-R34H原报告及现有CLI/Store。

只补两处：

1. PlanHomeMigration的is_admin取Store.IsAdmin/platform_admins，不读旧subjects.is_admin。
2. CLI begin/switch/abort在Home操作前校验解析后的actor是Lab管理员；保留默认owner行为时先明确解析再校验。拒绝/查询异常非零，Home/任务/迁移状态不变，保持已有actor审计传递。plan/status仍只读、不建表。

W5“actor只解析后忽略”不准确，当前已传到三个Audited方法，`_ = actorStr`仅冗余。CLI是持有DSN的受控管理入口，本修订为权威来源一致/防误用，不声称能防御持有真实数据库写权限的进程。

只做小型隔离PG目标测试：旧字段false+platform_admins有行允许；旧字段true+管理员表无行拒绝；普通actor操作另一owner被拒且状态不变；合法管理员目标UUID/100GiB及审计actor正确。复用fixture，不重跑GPU/身份/存储全矩阵。

可与原W5同时开始；交具体提交/ref、短报告docs/reports/W2-R34J.md与测试结果，本地提交不push。统筹合流后W5补最终角色回归。不sudo、不kubectl写、不真实库/Secret/账号/用户文件/NAS操作，不下载、不代改W3/W4产品。
