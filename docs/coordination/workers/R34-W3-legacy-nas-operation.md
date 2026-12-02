# 原 W3 R34：管理员 Home 迁移与旧 NAS 退役操作包

沿用原会话/分支，不新 worker。读中央 `docs/coordination/LEGACY-NAS-CLEANUP-R34.md`。R33 GPU配置已接受合流，无GPU返工；W1独立完成GPU镜像。本任务可与W2同时开始，最终状态切换对接W2的小CLI/契约。

用户已确认：保留当前管理员r8-admin（913005cc-de2e-4ecc-a987-8dd770bcaf98，UID/GID10000，Home100GiB），原文件迁入compute SSD Longhorn RWX；删除r8-member（ef9e04e7-5ecd-4248-8d0f-00eaf4a11286）及无用试验遗留；控制节点临时NAS退役。r22a/r22b现有个人盘与工作区、当前CPU模板不动。

只交**一个可审阅、默认只检查、可续接的operator包**，不执行现场。先列清精确对象与步骤，不扩成新存储系统：

1. W2门控管理员Home迁移期间的工作区写入，保管理员登录/角色。管理员文件复制到独立Longhorn RWX卷，最终绑定canonical `home-913005ccde2e4ecca9878dd770bcaf98`；现有NFS PVC不可原地换driver。用Retain预绑定/独立过渡claim等正规方式交接，源卷保留到真实验证成功。临时Quota只在必要且精确范围内调整，最后恢复由Runtime正常管理。不得与Runtime创建canonical claim竞争或通过关准入绕过。
2. 复制保隐藏文件/链接/模式及UID/GID；目标根权限和短用户名写入通过才交接。检查需要的工具/缓存，勿重下工作区大镜像。源 `/data/lab-storage-platform/users/913005ccde2e4ecca9878dd770bcaf98/home` 需要主机sudo访问，不假定空目录。可先提供一次精确只读主机检查；真正root只留用户终端。小型隔离fixture真实复制读回即可，无全盘SHA。
3. 旧member的Deployment `coder-3aaf7f16-e95f-4e45-a454-40a120aa249f` replicas=1但目前无Pod，不能直接算已退役。先通过正式Coder/Policy/IdP接口核身份、停/删其工作区、确认账本释放，再删除或禁用账号及其旧卷。Policy保留审计墓碑是可接受边界，不SQL级联删库。r8-admin不可停用/删除。
4. 7份其余旧NFS试验卷位于 `lab-coder-pilot-ws` 与 `u-585608cacffb4ccda426cec3c4d5dd6e`；中央 `target/review-legacy-addresses/storage-audit.json` 有确切PV/PVC元数据（非Secret），可读取作输入，禁止自行kubectl。旧u-585的Sts `w-06363c304869437abc36b40b36500fe7` replicas=0。列白名单检查引用后退役；不批量删除整个陌生namespace。
5. default旧Longhorn备份存储仍是 `.205:/data/lab-longhorn-backup`，两个旧测试卷用它。若保留历史，移到NAS独立子目录后读回/恢复核对，再退役旧target/试验卷；不能与nas-main目录盲合并。新/当前个人卷继续nas-main。旧fromBackup地址是历史来源，不强行替换不可变字段。
6. NAS为192.168.1.201、NFSv4.1 `/nas`，control .205，compute .210/.211；只compute `/data/longhorn`存个人盘。旧公开测试目录可按明确用途删除，若含应保留内容就归档NAS独立目录，禁止覆盖现有datasets/models。
7. 所有活动PV/备份/导出/旧控制器依赖消除后，才停止control `lab-nas-legacy-address.service` 与compute `lab-nas-legacy-route.service`，清理精确旧NetworkPolicy/导出/废弃执行器配置。10.0.0.0/8等私网排除规则、历史报告/迁移映射不可无差别替换。网关配置受保护时用用户终端步骤，不读取私钥。

交计划、检查入口、各阶段命令、失败时保留什么及恢复/续接办法；W2契约先可用简短stub建离线fixture，交付前接实际CLI，不能以等待为由不做独立部分。验证复制读回、retained PV交接/重复执行/输入缺失停止、错误owner拒绝及保护r22a/r22b；W5只复核这些新增路径。

禁止root/sudo、含只读的kubectl、真实库/Secret/账号/NAS/用户文件访问或部署/导入，不造真实Ready。统筹提供元数据，缺受保护现场信息明确写出一条最小收集步骤。无全SHA/旧矩阵、新worker/自动消息。报告 `docs/reports/W3-R34.md`，小提交本地保存、不push。
