# W2 R45 论文页面显示核验归档回执（15）

源码提交：`9cde0c70`。从 `4d657c99` 继续；仅改 `deploy/coder-candidate/r45/thesis`。

## 实际复跑

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
python3 -IB /home/jay1an/coder/development/scripts/review/r45/cloud-paper-web.py --receipts
# PASS isolated final receipt and pending separation
# Revoked student still sees submissions: False
# Requeued after watcher consumed delivery: False

python3 -IB /home/jay1an/coder/development/scripts/review/r45/cloud-paper-web.py --recovery
# 缺附件/错误内容/同大小/链接/错年份/错作者/错ID 均 409 PENDING；valid 200 QUEUED
# PASS recovered once, original approver retained

python3 -IB deploy/coder-candidate/r45/thesis/lab_papers_http_test.py
# lab_papers HTTP security/state PASS

python3 -IB deploy/coder-candidate/r45/thesis/browser_receipt_check.py
# BROWSER PASS receipt page state
# PASS Chromium receipt status
```

## 回执实现

- 从 Nextcloud 应用配置 `lab_papers` 的 `receipt_root` 读取；未配置保持原行为。
- 仅管理员配置的绝对目录；使用记录的 24 位小写十六进制 ID 读取 `<id>.json`；
  拒绝非绝对根、链接、非常规文件及超过 16 KiB 的回执。
- 仅 `QUEUED_FOR_WATCHER` 记录读取回执；先完成角色/所有权授权和 24 位 ID 校验，再读
  回执；未确认记录即使有匹配回执仍显示待确认。
- 回执必须是 JSON 对象并严格匹配：
  - 整数 `version=1`、`state="ARCHIVED"`；
  - 匹配 `submission_id`、`owner_id`、整数 `year`；
  - 64 位小写十六进制 `sha256` 与原附件摘要一致；
  - `archived_at` 为严格有效 UTC `YYYY-MM-DDTHH:MM:SSZ`。
- 有效时学生本人、教师和具有教师组权限的管理员看到「已归档」与归档时间；
  无回执显示「已交付，尚未完成最终归档」；损坏/不匹配显示「归档结果待核实」；
  学生无权和撤权状态不泄露任何回执信息。
- 回执只用于展示；GET 不写状态、不写回执；失去回执后实时恢复未完成显示，且不能再
  次投递（持久 `QUEUED_FOR_WATCHER` 保持）。

## 测试补充

- `lab_papers_http_test.py`：有效回执学生/教师可见；损坏 JSON、超大、错作者、链接
  回执拒绝并显示待核实；删除回执不再显示已归档；撤组后 403；
- `browser_receipt_check.py`：Chromium 实际打开页面，验证已交付有有效回执显示
  「已归档」，未确认记录仍为「待教师确认」；
- 保留上一轮恢复、并发、接收失败、跨年同名、按年筛选、权限与撤权测试。

## 边界

仅隔离实例和合成回执；未写真实回执目录、未改现场归档服务、NAS 或历史档案；无 sudo。
最终回执格式由现场只读服务提供，应用不实现现场写入。
