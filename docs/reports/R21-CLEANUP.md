# R21：清理无用旧维护生成物

2026-11-24，依用户“无用旧数据可删、不需要回退”的指示，删除以下已停用的旧目录配额维护生成目录；检查为当前用户所有、非符号链接、无子挂载。未新建归档/回退包或SHA清单。

- `/home/jay1an/coder/target/ssd-maintenance-r18b`
- `/home/jay1an/coder/target/ssd-maintenance-r18c`
- `/home/jay1an/coder/target/ssd-maintenance-r18d`
- `/home/jay1an/coder/target/ssd-maintenance-r18e`
- `/home/jay1an/coder/target/ssd-maintenance-r20`
- `/home/jay1an/coder/target/ssd-maintenance-r20b`
- `/home/jay1an/coder/target/ssd-maintenance-r20c`
- `/home/jay1an/coder/target/ssd-maintenance-r20d`
- `/home/jay1an/coder/target/ssd-maintenance-r20e`

共 9 个目录，文件逻辑大小 583417 字节。只清生成物；源码/报告、镜像缓存、账号数据库及未识别个人文件未删除，实际 `/data`/NFS/PV/PVC 未操作。旧报告中的包路径现在是历史引用。
