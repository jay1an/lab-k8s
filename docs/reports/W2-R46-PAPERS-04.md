# W2 R46 第四轮 · 发表年份、分页与失败状态

源码提交：`f08af424`。起点 `9270bc64`。仅改 `deploy/coder-candidate/r45/thesis/lab_papers/lib/Controller/V2Controller.php` 和 `tests/r46_api/run_v2.py`。

## 复跑

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
bash deploy/coder-candidate/r45/thesis/tests/r46_api/run.sh
# R46 year/filter/search/pagination PASS 106 106
# R46 v2 API PASS (...)  # 含 101 MiB
# R46 W3 real Directory + W4 template compatibility PASS

python3 -B -m unittest discover -s deploy/coder-candidate/r45/thesis -p test_workflow.py
# Ran 9 tests OK

python3 -B /home/jay1an/coder/development/scripts/review/r45/cloud-paper-web.py
# PASS same title across two years, selected year delivered once
# Revoked student still sees submissions: False
# Requeued after watcher consumed delivery: False
```

中央审计：

```bash
R46_AUDIT=1 W2_REF=$(git rev-parse HEAD) \
  bash /home/jay1an/coder/development/scripts/review/r46/third.sh
```

结果：大部分检查通过（含目录、私有草稿、真实 W4 浏览器、个人/公共 DAV 导入、缺项原因、撤权、改派拒绝、归档、分页、年份/状态筛选、XLSX 年份、bundle、101 MiB、修订等）。退出 1 的 3 项为：

```text
FAIL failure linked to manifest
FAIL failure visible
FAIL failure in review
```

这是中央第三轮固定 W1 生成的 failure 记录 `manifestSha256: null`；本轮按共享约定拒绝空摘要，必须由 W1 第四轮写入已核实摘要。W2 侧的有效摘要失败样例已由 `run_v2.py` 验证（state=failed、review 可见、重试保留编号、无新队列/回执误判）。

## 变更

1. **年份与筛选**
   - `dto` 输出 `year`：仅 `publicationStatus=published` 且 `publishedAt` 为严格合法 YYYY-MM-DD 时取该年；未发表为 null，不用 archiveYear 冒充。
   - `archiveYear` 单独保留；台账/审核/文件清单导出使用同一 `filterItems` 结果，并带 year 列。
   - `filterItems` 支持 `publicationStatus`、`status`/`workflow`、`year`、`student`/`owner`、`advisor`/`advisorUid`、`project`、`doi`、`number`、`search`/`q`；search 匹配标题或作者（也匹配 DOI/编号），同时传 `search` 与 `title` 使用并集，不误删作者匹配。
   - W4 浏览器测试中的 `title` 与 `search` 组合、`publicationStatus`、年份筛选、XLSX 实际年份均通过。

2. **分页与稳定排序**
   - `GET /papers` 返回 `items,total,nextCursor`；支持 `limit`、`offset` 和不透明 base64url `cursor`；末页 `nextCursor=null`。
   - 排序为 `updatedAt` 倒序，更新时间相同按 ID 稳定排序；total 仅统计当前授权范围内记录。
   - 测试 102 篇新增后以 `limit=1` 逐页取全 106 篇，无重复/丢失。

3. **失败记录与重试**
   - 新增统一 `effectiveState`：有效回执优先 -> archived；否则有效失败 -> failed；否则磁盘状态。
   - `failure` 严格校验 schema=2、paperId、version、非空 64 位 manifestSha256（匹配当前版本摘要）、状态 failed、编号（如提供）、有效 ISO 时间；不接受空摘要、旧版本或旧论文错误。
   - 列表 review 使用有效状态，失败记录在待审可见；详情 actions 增加 retry/approve；失败时 approve 只记录重试审计并保持 failed，不误返回 queued；同一队列不生成第二份清单、不重复发号；失败记录清除/回执到达后恢复 queued/archived。
   - 同秒失败、重试、回执优先、失效权限与重复点击语义由 `run_v2.py` 的失败/重试及 `run_w3_compat.py` 的撤权测试覆盖。

4. 保留前三轮：101 MiB 数值偏移排序/流式上传下载、撤学生/教师组即时拒绝、W3 canAssignAdvisor 改派、ZIP 台账与 bundle W1 导出。

## 真实与模拟边界

- 临时 Nextcloud 34/SQLite/本地账号/合成附件；W3 977de1d5、W4 9d7df1c1、W1 361658d8 从中央提交只读取得，不覆盖真实实现。
- `run_v2.py` 前半使用 W3/W4 测试替身，后半使用真实 W1 消费者生成回执/失败相关测试；101 MiB 为合成内容。
- 中央 `third.sh` 使用固定组合与临时实例；其 3 项失败来自固定 W1 空摘要 failure 记录，不代表 W2 接受空摘要，也不降低断言。
- 未接生产 OIDC、NAS、真实 NFS/异机恢复或现场部署。

## 遗留风险

- W1 第四轮修复 `failure.manifestSha256` 后需重新跑 `third.sh`；当前 W1 旧失败记录按规范被拒绝，不显示 failed。
- 未做真实超大文件容量/性能、真实 W1 失败批次全字段、生产备份和浏览器中文视觉验收。
- W4 固定 877e6466 的年份筛选/搜索/分页已通过中央审计；后续 UI 变更需再回归。
- 历史版本导出 ZIP 和 bundle 依赖 W1 受保护 archive root 及部署 worker。

## 回退

`lab_papers.v2_enabled` 默认关闭；回退关闭开关并保留旧 `data/lab_papers`、v2 论文/上传、队列、W1 archive/receipts 与历史版本，不删除、不迁移；停用新路由/worker 即恢复旧版。W1 failure 记录只读，不写现场归档。
