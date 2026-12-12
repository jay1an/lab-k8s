# R45 · 首次创建与个人盘备份

2026-12-12，中央基线 `617f99d`。这两项可与 W1、W2 的资料库修订并行，可单独验收。两段分别转发给原 worker。复现脚本从指定提交导出到临时目录，使用现有依赖、合成身份与回环服务。未提交的修改不会参与复测。

## 转发 W3 · 个人盘自动备份选卷

沿用 `/home/jay1an/coder/worktrees/w3-round6-joint` 的 `003be01`，对照中央 `617f99d`、`services/lab-runtime/internal/controller/home_recurring.go` 与中央 `docs/reports/COORDINATOR-R45-REVIEW.md` 最新复审。与 W1/W2/W4 独立。请先运行以下命令，修订后用新提交复跑。

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
/home/jay1an/coder/development/scripts/review/r45/check.sh home "$(git rev-parse HEAD)"
```

原单测只确认每天的 RecurringJob 被创建。新用例模拟已绑定的 Longhorn 盘，发现没有选中这个任务的 PVC 或卷标签。现场四块个人盘都只有 default 组，当前没有定时任务。只凭现场无任务不能推断用户曾启用自动备份。

- 按 [Longhorn 1.13 选卷规则](https://longhorn.io/docs/1.13.0/snapshots-and-backups/scheduling-backups-and-snapshots/) 让本人的任务只选本人当前卷。校验 owner、PVC UID、PV claimRef、CSI driver 和真实 volumeHandle，覆盖后端缩名。用 PVC 作为来源时核实 source 标签和既有卷标签的处理。不要把所有用户的任务放到共同选中的组。
- 隔离两个 UUID 与不同周期，证明各自精确选中一卷，禁用、手动模式、改频率、重复 reconcile、启用前已有绑定、对象替换及回滚均安全。保留原有备份、无关任务与标签，验证最小 RBAC。不要改现网周期、GPU、出网或启停规则。
- 核对定时备份完成、失败和无新数据时的结果怎样到达 Policy 与门户。手动备份有 claim/report，定时任务不能借用别人的成功记录。现有接口若缺回传，给出具体字段和失败用例，交统筹协调 W2。建好计划不算备份成功。

交单独的产品提交、目标测试和 `docs/reports/W3-R45.md`，写明还需真实卷验证的动作。仅用临时目录和 fake API，不碰真实卷、集群、凭据或用户文件。统筹在合流后独立复跑，再安排试验卷实测。

## 转发 W4 · 新成员首次创建工作区

沿用 `/home/jay1an/coder/worktrees/w4-round6-joint` 的 `30dd72a`，先对照中央 `617f99d` 的 `GuidePage.tsx`、`OverviewPage.tsx` 和 `NewRequestPage.tsx`。本项独立于 W1/W2 与资料库接线。请用以下命令复现，修订后用新提交复跑。

```sh
cd /home/jay1an/coder/worktrees/w4-round6-joint
/home/jay1an/coder/development/scripts/review/r45/check.sh portal "$(git rev-parse HEAD)"
```

- 在普通新成员 `onboarding` 夹具下，总览提示「工作区启动被阻止」，但 CPU 池卡片和申请页的「创建工作区」都仍跳到 `/templates`。申请页下拉框也有直接跳转。按服务端实际账号、个人盘就绪与容量配置、CPU 池开放和审批状态统一判断。未满足时说明具体原因，带到个人磁盘或给出联系管理员的下一步。已就绪的 `basic` 两处仍可进入官方模板。保留浏览模板、查看现有工作区和连接功能，后端照常负责准入。
- 当前总览卡片名是「CPU 池」，申请页是「CPU 工作区」。让指南按实际按钮指路，保留中央已修正的「实验室账号」和校外需开通 VPN。申请页总说明同步基础 GPU 可直接使用、额外额度需审批。不要给未授权的出网、临时卡自动停止或备份完成作承诺。
- 增加未配置、配置中、失败、停用、正常就绪及等待后恢复的回归，检查下拉框和直接入口，确认已有工作区仍能打开。运行相关 Vitest 和类型检查。保留当前排版和主题，本轮不改视觉设计。

仅交此次首次使用流程的独立增量提交和 `docs/reports/W4-R45-STUDENT.md`。不启用公共资料、不合入其他分支、不发布，不接触现场。统筹可单独拣选该提交，资料库继续等正式 HTTPS 和目录实证。
