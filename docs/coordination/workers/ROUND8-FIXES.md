# R8定点修订：完成身份退出与可执行试点包

本轮已经交付并合成；旧21/5、前端25项及正常身份退出10项现已通过。当前只执行
[ROUND8-JOINT.md](ROUND8-JOINT.md)，原提示词保留历史，不重派完整一轮。

先读中央`/home/jay1an/coder/development/docs/reports/COORDINATOR-R8.md`和旧平台退役记录。
四方成果已合成，定位`coordination-round8-review-v1`，尚未通过完整退出/部署准备验收。
继续原W1–W4、原工作树/现有分支，不新worker/分支，不reset。用户手动转发任务，
不自动消息其他会话；统筹只指导/集成/验收，产品由worker实现。

| worker | 本轮提示词 | 合流次序 |
| --- | --- | --- |
| W1 | R8F-W1-deployable-inputs.md | 先做持久库/Home/镜像来源与生成器；最终包等共同ref |
| W2 | R8F-W2-identity-config.md | 优先交OIDC-only/退出新候选及无循环的分阶段输入 |
| W3 | R8F-W3-final-bundle.md | 可以先修范围/回滚，最终消费W1/W2输入和W4公开配置 |
| W4 | R8F-W4-logout-state.md | 可以先修页面/检查，完整浏览器必须等W2新活handoff |

本轮补缺，不重派已过R6/R7或无关Go/全前端矩阵，不把“未部署”本身当worker越权问题。
交付应足以让操作员按明确阶段执行；尚需root的目录/配额/镜像导入、证书/网关等最后动作
留下准确命令和失败条件，worker不执行。不能只把所有缺项指给另一个worker。

共同输入由W2整合已有candidate schema或提供明确适配，不能再并列增加一份互不兼容
的配置；W1/W3报告写消费的schema/文件名/版本。取得UUID后先能输出Home/Namespace
输入，之后再发布/固定模板，不因缺模板UUID阻断Home准备。初始零额度与正式额度的启用
阶段明确，只有Home/准入/可信模板准备好后才向普通成员开放。

W1核心二进制hash没改可复用并记录来源；核心镜像/数据生成器可先准备，Portal最终产物
等W4合流。统筹给出最终共同ref后再冻结发布manifest，避免反复重建和互相等待。

旧Coder/旧门户/遥测/4190已经退役，18卷和数据备份保留，不自动恢复或覆盖。当前4302
候选保持到原TTL，不原地改它；W2/W4用新run/空闲端口做修订验证。下次真实部署仍需
独立候选Namespace/新库/新Home。root、集群写/server dry-run、原有账号/库、NFS/配额、
镜像导入、DNS/TLS/网关切流均不执行；本次旧平台退役授权不扩大到新部署。

各自交`docs/reports/W<n>-R8F.md`、修改和必要的正负对照；证据/凭据/截图留私有忽略target。
与统筹探针接口有调整时可适配调用，不削弱必须拒绝/必须成功的行为判据。
