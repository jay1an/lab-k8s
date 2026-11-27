# 原 W4 R25F：只修一条资格提示回归

沿用原工作树/分支和904f744。配色四项14.64/5.62/14.64/5.62、12项相关UI与候选截图已接收，
不返工主题、不重构CSS、不重编Coder中文资产。

`ResourcesPage.tsx` 为了去除控制节点重复说明，将所有 `workspace_eligible=false` 的
eligibleText 都变成null。计算节点仍显示“接收普通工作区”的角色说明，却丢了服务端明确
的“不接收普通工作区”，不能只对control正常样例验收。

只针对控制节点已有同义说明时去重；计算/其它节点 false 仍要明确显示不可接收，unknown
继续未知，true正常。不改API字段、权限、调度、节点角色或真实数据。

复现（中央QA只复制临时源码，不修改你的工作树）：

```bash
python3 /home/jay1an/coder/development/scripts/review/r25-regressions/run-portal.py \
  --source /home/jay1an/coder/worktrees/w4-round6-joint
```

修后跑这1例、resources原回归和主题4项即可；不必重新拍无变化的全套截图。
顺便将用户页面“本轮未提供”等开发轮次文案改为正常产品说明，无新删除按钮/动作。
交 `docs/reports/W4-R25F.md`。W2可同时修，W5等双方完成后；不新worker、不sudo/集群/账号/
工作区/部署/下载/SHA/旧矩阵，保留你的未跟踪QA文件。
