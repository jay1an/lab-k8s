# W2 R45 论文接收批次恢复校验（14）

源码提交：`a069a432`。从 `fdcfbb40` 继续；仅改 `deploy/coder-candidate/r45/thesis`
中的论文应用和测试，未回退按发表年份管理。

## 实际复跑

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
python3 -IB /home/jay1an/coder/development/scripts/review/r45/cloud-paper-web.py --recovery
# recovery missing 409 PENDING
# recovery changed 409 PENDING
# recovery wrong-year 409 PENDING

python3 -IB /home/jay1an/coder/development/scripts/review/r45/cloud-paper-web.py
# PASS same title across two years, selected year delivered once
# Revoked student still sees submissions: False
# Requeued after watcher consumed delivery: False

python3 -IB deploy/coder-candidate/r45/thesis/lab_papers_http_test.py
# lab_papers HTTP security/state PASS
# 包含有效批次恢复、错 submission_id/错作者拒绝
```

## 修复

- 仅当提交状态为 `PENDING`、接收目录已存在时进入恢复校验：
  - 清单必须可解析且 `state=QUEUED_FOR_WATCHER`；
  - 逐项核对提交 ID、作者、标题、年份、正文、发表信息、DOI、文件描述；
  - 附件必须是普通文件、非链接，实际大小与 SHA-256 均与记录一致；
  - 拒绝残缺、错配、错 ID、错作者、错年份批次，返回 409 中文「状态待核实」；
  - 任何失败均保持 `PENDING`，不覆盖、移动或清理异常接收目录。
- 完整一致的已有批次可恢复为已交付（`QUEUED_FOR_WATCHER`），保留原确认人
  `archived_by`，不重复投递；
- 已持久交付且接收程序取走目录的情况继续按原幂等状态处理；
- 不把已交付称为最终归档；权限、撤权、按年筛选和界面不变。

## 验证边界

- `cloud-paper-web.py --recovery` 三例均为 409 且状态保持 `PENDING`；
- `lab_papers_http_test.py` 新增有效批次恢复、错 submission_id、错作者测试通过；
- 正常 `cloud-paper-web.py`、Chromium 浏览器测试保持通过；
- 未接真实 watcher、NAS、历史档案；未操作现场或中央代码；无 sudo。物理归档目录和
  最终回执仍待中央现场核实。
