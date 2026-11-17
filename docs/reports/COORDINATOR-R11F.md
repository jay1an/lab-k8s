# R11F：生产身份镜像独立验收通过，A0基础窗口准备完成

日期：2026-11-17（新加坡）。**W2本轮任务关闭，全部worker暂停**。没有新的业务重做任务。
协调定位 `coordination-round11-identity-accepted-v1`。

## 合流与镜像来源

W2 `6aa5bb5` 已合为中央 `5a3920c`；报告 `8144e4a` 合为 `e2f9271`。仅新增身份镜像
Containerfile、修改Keycloak部署image/optimized参数；四个R10服务的业务源码与产物保持。
业务基线61ebbe4继续有效；候选身份部署配置由本次合入点补充，不把旧包sourceRef改成新ref。

- 实际base：官方26.8.2 amd64 manifest `sha256:4da21f9a53bcbac1026a0d654b740a81e98e5de4c45457076acc74b4d94b1551`。
- 实际新manifest：`sha256:111d57b9d6704a9e70678213ca1d39da99ff3e5f1d856eb3fe982e91171d2f0c`。
- config：`sha256:f5b436f623c4a0966dd4bdb8d2bebefb91a56273cf11b3dbff4d8c7cadccdb5f`。
- OCI文件SHA：`220721332e3248432f5f688d3fd62dd4117441d9bb2fcbe69d41246fae4f99a0`。
- Containerfile SHA：`4852f1bf12bf106b9d313e52ff89bb55f712c2cac940245b13ea5c97f0f22e71`，
  与W2实际构建上下文逐字节一致。前四个rootfs层与已拉取官方base一致，第五层为构建产物；
  history含准确的postgres/health/metrics构建命令。最终USER1000，CMD为start --optimized，
  镜像Env无密码/Secret配置。

## 中央实际复验：8通过 / 0失败

没有只读取W2结果。新建自己的rootless存储、user/net namespace和真正PG18.6容器，
临时数据库仅在tmpfs，使用新生成的合成凭据；不连接55432或任何集群/真实数据库。

1. 实际OCI的manifest/config/五层，共7个blob的大小与SHA均通过。
2. 构建上下文与已合入Containerfile一致。
3. 新镜像UID1000/GID0、只读根、空data/tmp tmpfs，第一次启动：ready200、live200、metrics404。
4. 第一次写入合成realm标记并读回成功，然后真实停止/回收Keycloak。
5. 丢弃Keycloak data/tmp，使用同一PG进程重启新容器：再次ready200、live200、metrics404，
   同一realm标记读回成功，证明本项持久化来自PG。
6. 两次日志均无启动时augmentation或只读文件系统错误。
7. 两次实际运行配置均验证非root/无cap/noNewPrivileges/私有网络，无管理宿主端口。
8. 两次Keycloak和PG均wait回收，私有构建存储无遗留容器。

证据：`target/review-round11f-2fa08baf/review.json`（8/0），实际HTTP/realm与进程结果在
同根 `smoke-pass2/`。QA补齐了预期HTTP404的精确判定、完整检查数量、就绪后回调门槛；
原先只记录部分200的结果不拿来当metrics负例通过。本轮真正检查了全部200/200/404。

初次复跑遇到OCI名称映射问题而非服务问题：归档index只有部分名称`r11`，Buildah默认
加载为`localhost/r11:latest`。统筹在自己的存储按已验证config ID加了QA别名后完成复跑。
原归档不变。后续containerd导入要提供`--base-name localhost/lab-keycloak`并增加精确
manifest别名、读回manifest/config和CRI解析；**候选可以预加载，不强制新建registry**。
没有因此给W3重派已完成的任务，也没有改镜像摘要。

## 封存交付

`/home/jay1an/coder/target-r11/keycloak-20261117T050029Z`，0700，21个payload文件SHA验证通过。
含实际OCI、源码/部署清单、独立证据以及五镜像合并来源；四个旧归档用准确的R10绝对路径
引用，不误指向本supplement。原R10/R9E封存包不改。

- supplement manifest SHA：`e369894d3fd359fe4e7f931f0d764c8560bf038b380e4a9511cc6149752fe22f`。
- SHA256SUMS文件SHA：`51a2ce12a9f73f2cd1e9e2495416041b53676539d37d8c7e85eee7ef69f8dd82`。
- OCI为274,734,592字节；没有集群导入、registry推送或正式TLS/CA/网关写。

## A0首次集群窗口已具体化，等待用户确认

[A0操作范围与回滚](../coordination/JOINT-A0-R11F.md)对应实物目录
`/home/jay1an/coder/target-r11/foundation-a0-v2`。已准备11对象（2NS/3PV/3PVC/1Secret/1Service/
1StatefulSet）、独立三库SQL、私有随机新凭据、root目录准备器和校验清单。所有密码只在
本地0700/0600文件，未进入Git、工具输出或真实Secret。

普通用户运行root准备器默认检查exit0：节点/集群UID/数据盘UUID/新目录与对象无冲突、
源包和计划校验通过，**没有文件系统或集群写**；PG实际节点缓存就绪检查留给确认后的
管理员步骤。runtime-pack原有内部SUMS也独立exit0。

候选三库SQL另外在新的临时PG18.6容器执行，密码替换成测试随机值，实际创建三库并核对
三个owner完全一致，exit0；没有用计划中的未来密码测试。证据
`target/review-round11f-2fa08baf/provenance/candidate-ddl-review.json`。该临时容器已停止回收。

最终A0包还把已规划的备份PVC实际挂到PG的 `/var/backups/lab-candidate`，从而无需再次
提权拷贝新库备份。临时只读PG18容器另做了相同可写备份挂载：三库初始化后globals导出、
三份custom dump及逐份pg_restore --list均成功；未改旧源模板或旧数据。证据
`provenance/candidate-backup-review.json`。锁定使用foundation-a0-v2，之前未执行的v1仅保留为草稿。

本轮没有root、集群写（含server dry-run）、真实数据库/账号/Secret、NFS/配额、正式入口
变更。候选NS/PV仍未创建，旧9PV+9PVC保持。本次新请求是首次集群写，不能把之前的构建
确认当作部署许可；用户确认后只执行A0白名单，Home/准入/CPU/GPU/网页仍按后续窗口推进。
