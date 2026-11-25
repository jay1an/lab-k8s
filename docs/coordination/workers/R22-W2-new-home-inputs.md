# 原W2：两个新测试成员与Home真实接口输入

现在开始，与W1/W3并行。沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence` 原分支，从df4eeb6/57edf18已验状态继续；不新worker/worktree。先读中央 `/home/jay1an/coder/development/contracts/R22-NAS-HOME-PILOT.md`。只改 `services/lab-policy/scripts/pilot/` 新R22材料、必要的本处阻断修正及自己报告，不改W1/W3/前端或重写旧协议。

现状：新NAS .201，control .205，compute .210/.211，三节点Ready；NAS30000000MB。旧两用户Home仍control NFS/100Gi，R21U两个后端已上线且观测过。我们先用两个**新**member验Longhorn Home，不能借同名替身/原有账号UUID或SQL改旧Home来造READY。

1. 先交给W3可消费的小JSON输入说明和正常API执行顺序：在现有候选IdP/官方Coder创建两个测试OIDC成员→核对Coder UUID→以现有Lab管理员配置预算/登记稳定UID/GID和合法短用户名→NamespaceReady→请求longhorn Home→等待真实初始化回报。复用已有接口和账号流程；不要手插READY/重建旧账号、给member授owner/管理员或改已有用户预算。
2. A/B测试容量分别1Gi/2Gi，均GPU0/scratch0。A允许两个各1CPU/2Gi的CPU workspace，B一个；这些是独立试点额度，不覆盖原100Gi/CPU预算。真实UUID/身份未取得时执行入口必须停止，不把合成/示例值当部署输入；密码/token经现有受保护输入/Secret引用处理，不入参数、日志或Git。
3. 用实际Policy cmd或真实Store+随机PG，定向证明新身份Home配置/领取/init回报/READY、另一owner改Home或读备份拒绝、失败不刷新上次备份成功时间。重点复核从正常接口可达，不再重跑认证/DTO/旧reservation全矩阵。若现有路径已满足，交可直接用的步骤即可，不为本轮强加新API或通用框架。
4. 备份目标的真实接线由W1/W3保证新卷选nas-main。Policy配置URL和平台显示不能冒充Longhorn已可用/已备份；不要擅自切线上LAB_HOME_BACKUP_TARGET。需要字段变更先交最小契约与样例给W3，由用户转交，不自动消息。

不sudo/SSH/真实API/集群/库/Secret/账号/NAS，不下载或构建镜像。交小ref与 `docs/reports/W2-R22.md`，明确可复用的接口、真实执行输入和还未做的现场动作。W3可同时准备，不等你全部结束；W4暂停，W5等三方齐再验。
