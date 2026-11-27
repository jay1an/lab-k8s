# 原 W4 R26F：CPU卡最后一行文案

dfd5972颜色/CPU字段和时长判断、8项相关UI/中央原pool用例已过，截图已实际查看。
不返工样式/退出逻辑/布局，不重拍整套截图。

CPU卡底部仍出现“开放表示可以提交申请，不代表当前有空闲 GPU”。用户要求CPU池只呈现
CPU/内存，此行也要按isCpu区分；GPU卡保留原提示。CPU文案应反映额度与实际调度，不承诺
开放就一定有资源；不改权限/调度或增加假能力。

中央 `scripts/review/r26-regressions/pool_fields.test.tsx` 已增强为检查**整张CPU卡**没有
GPU/显卡内容，复现：
```bash
python3 /home/jay1an/coder/development/scripts/review/r26-regressions/run-portal.py \
  --source /home/jay1an/coder/worktrees/w4-round6-joint
```
现1例失败，确认来自这句页脚。只修这一行/条件文案，跑该例和CPU/GPU池原两例即可。
交 `docs/reports/W4-R26F.md`，不重构、不root/部署/真实账号/下载/SHA，不新worker，保留QA文件。
可与W3、W5镜像验收同时做，无依赖。
