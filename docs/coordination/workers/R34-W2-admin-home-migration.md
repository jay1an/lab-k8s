# 原 W2 R34：管理员旧 NFS Home 迁移状态入口

沿用原会话/分支，不新 worker。读中央 `docs/coordination/LEGACY-NAS-CLEANUP-R34.md`。R33 GPU Policy已通过，本轮不返工GPU。

用户已确认保留 r8-admin（913005cc-de2e-4ecc-a987-8dd770bcaf98，当前Lab管理员），把其100GiB Home从旧控制节点NFS迁到Longhorn RWX；删除旧r8-member及试验遗留。实际迁移与删除由统筹/用户联合执行，worker无现场写权限。r22a/r22b个人盘与预算不动，管理员角色不改。

已确认当前 `RequestHomeProvisionKind` 不支持已有NFS Home变更backend；同容量只返回原Home，不要当作可迁移。请补最小可操作的迁移入口，**优先一次性管理员CLI/受控事务，不搭整套迁移系统或新前端**。不允许交一段裸SQL让操作者随意改READY。

先给W3一个简短命令/状态契约，随后完成：

- plan默认只读，固定owner/旧Home及PVC前置条件，配置/DSN从私有文件或环境读取，凭据不进argv/日志/Git。
- begin须与创建工作区争用同一账本/账号锁，确认无活动预留/任务；迁移期间阻止新工作区写旧盘，但管理员仍可登录/管理。保存旧Home状态及审计，不自动排队旧NFS provision，不将新盘提前标READY。
- W3在外部完成文件复制和canonical PVC交接后，再提交切换：保持owner、UID/GID10000、短用户名r8-admin、100GiB；指向lab-home-longhorn/driver.longhorn.io，复用正常Runtime实际容量/初始化/上报链收敛READY。旧NFS的project-quota证据不能冒充新盘证据。复制成功本身不等于新Home READY。
- 可重复执行；复制/提交失败仍保留原盘与检查点，给出准确续接/中止边界，不能把后台旧上报或迟到租约覆盖到新Home。
- r8-member清理由W3操作包通过正常接口组织。若Policy只有suspend没有DELETE，说明保留审计墓碑/禁用语义，不添加全库级联删用户捷径。

自有随机PG验证原NFS→迁移中拒绝start→切换待真实上报→正常READY、busy拒绝、失败续接/重放、另一owner及管理员角色不变；只测新入口与必要相邻边界，无旧大矩阵/SHA。需要观察输入就交明确契约，不能伪造现场Ready。

不运行root/kubectl/真实库/账号/Secret/NAS/用户目录，不代改W3，不下载/构建镜像；若不需服务镜像更新，明确说明。中央已合GPU W3 c496814，但产品基线只取本任务必需代码。报告 `docs/reports/W2-R34.md`，本地提交不push；给W3可独立消费的小提交/命令，不等大包。
