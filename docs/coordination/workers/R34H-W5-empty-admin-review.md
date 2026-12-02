# 原 W5 R34H：只验本次空管理员盘迁移

沿用原W5会话/工作树，不新worker。完整候选冻结 **3324fb07ae0c3026cce2d3ae0319efb995d602db**，中央`/home/jay1an/coder/development`。安全读取该ref快照，不覆盖其它改动，不改产品。

先读 `docs/reports/COORDINATOR-R34G-ACCEPTED.md`、`deploy/candidate-artifacts/legacy-nas-r34/admin-empty/README.md`。用户root输出确认r8-admin旧Home为空、10000:10000/0700；元数据已存`docs/coordination/evidence/R34/control-host-metadata-20261202.json`。保持同UUID、100GiB、登录和Lab管理员角色，r22a/r22b保持。实际source backend为空字符串的旧NFS形态、initialized=false，且**home_identities行缺失**；执行顺序已要求正常storage接口先登记10000/10000/r8-admin。

这次限定空盘：不执行通用非空copy、不建过渡PVC、不改200GiB临时额度。新Volume/PV、旧claim保留后受控替换同名canonical PVC，再switch/Runtime READY。实际门控窗口必须重新检查源为空，否则停；这些是候选输入，真正主机执行包由统筹在本轮通过后准备。

只验新增链，保持短：

1. 使用实际W2 CLI/Store与W3 adapter/operator，复用中央 `scripts/review/r34-migration-review.py --abort-boundaries --w2 <冻结源> --w3 <冻结源>`，6suite实际执行无skip。再核对PENDING/LEASED中止、迟到上报拒绝、另一owner/角色不变，不重跑旧GPU/身份/存储大矩阵。
2. 在自有PG fixture通过正常storage登记UID/GID10000，旧legacy空backend Home begin→COPYING拒绝start→switch创建任务→Runtime领取/正常初始化及READY报告链；不直接SQL写READY。合成CSI事实须标为协议测试，不冒充物理卷证据。Lab管理员取platform_admins，别将旧subjects.is_admin投影当唯一权限依据。
3. 检查admin-empty这三对象和target：后端Volume真的有声明、同一handle、100GiB/RWX/Retain、nas-main、owner标签/canonical名字；没有200GiB Quota补丁、没有工作区ownerReference或控制节点副本配置。旧NFS PVC不可原地改driver，阶段顺序必须在门控内。
4. 空目录限制/旧盘保留/正确绑定后才abort、未知source不切换、READY只能来自正常观测。这次不批准通用非空复制工具；旧成员删除/237KiB备份转NAS/关旧地址属于通过后联合执行，不要求你执行现场。

上轮R33K原报告保留。其两条GPU阻断已由统筹单独闭环：实际模板在Agent前export PATH，完整环境4/4（负对照保留）；原OCI已在私有普通用户containerd实际import，固定c652引用可解析且config一致。无需重做GPU或再为PATH派W3；GPU节点准备可与本任务并行。真正T4运算/节点缓存仍现场边界。

无root/sudo、kubectl/真实库/账号/Secret/NAS/用户目录/工作区/导入动作，无下载/全SHA；允许自有临时PG/目录，清理自己的资源。不代修产品、不自动联系其它会话。发现问题给具体复现，区分本次受限输入与未批准的通用复制能力。

交 `docs/reports/W5-R34H.md` 与短QA/结果，本地提交不push。通过仅表示此候选可进入受控空盘切换窗口，不宣称已经迁移或旧NAS已经退役。
