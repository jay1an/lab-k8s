# W1 R46-04：失败记录对应被拒收版本

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `9eca448a`；源码/测试提交 **`d3afc189`**；本报告另行提交
- 仅改 `deploy/platform/nextcloud/paper_archive/` 与本报告；无 sudo/现场/真实账号/数据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
python3 -IB -m unittest discover -s deploy/platform/nextcloud/paper_archive/tests -p 'test_*.py' -v
R46_AUDIT=1 W1_REF=$(git rev-parse HEAD) bash \
  /home/jay1an/coder/development/scripts/review/r46/third.sh
```

```text
paper_archive tests: Ran 9 tests ... OK
R46 third.sh: 输出包含
  PASS failure linked to manifest
  PASS failure visible
  ...
  FAIL failure in review
  FAIL list pagination for current UI
  FAIL filter year
  FAIL ledger year
  FAIL filter publicationStatus
  FAIL ledger publicationStatus
  exit 1 / BLOCKED (W2 第三轮固定版本的剩余项)
```

W1 相关的失败记录绑定和页面可见性在中央复测中通过；其余失败属于 W2 第三轮固定版本，
按派工要求未降低断言。`git diff --check` 通过，提交后工作树干净。

## 2. 修复

- `process_queue()` 在 READY 校验、manifest 身份验证（paperId/version）通过之后、后续处理
  (附件 SHA、版本/编号冲突、批次/派生写入等) 失败时，从**本次处理上下文**携带：
  - `manifestSha256`：原始 manifest 字节 SHA-256；
  - `number`：已核验编号；
  - `version`：已核验实际版本；
  - 安全的失败文本、`attempts`、UTC 时间。
- 失败记录路径使用实际核验版本：`failures/<paperId>/v<version>.json`。不再用事后重新读取
  已变更 manifest 的方式归属旧错误。
- 清单缺失、不可解析、身份无效或 READY 不匹配时无法验证 manifest，记录保持
  `manifestSha256=null`、`number=null`（不假装绑定）。
- 保留失败记录只读 0440、`attempts` 递增、UTC 毫秒/微秒兼容时间、`retryable`；成功重试后
  清除活动失败记录并写正常回执；失败不写成功回执。
- 失败记录字段：schema、paperId、version、status=failed、code、message、reason、
  manifestSha256、attempts、at、number、retryable。失败文本不包含凭据/他人信息。
- 新版本失败只写对应 `v<version>`，不会改写/绑定旧版本回执或旧版本失败记录；W2 保持严格
  manifest SHA 匹配，未放宽验证。
- 新增 `process_queue()` 集成回归（非手工 `_failure`）：
  1. 正文损坏：失败记录绑定正确 manifest SHA/number/version；
  2. 同版本重复失败：attempts=1→2；
  3. 恢复正确字节后重跑：archived、receipt 写入、failure 清除；
  4. 缺失 owner 的无效 manifest：manifestSha256/number 均为 null；
  5. 同篇 v2 正文损坏：只产生 v2 failure，v1 receipt/failure 不变。
  以上覆盖嵌套中文/空目录/双版本/并发/审计/备份/导出等原 8 项测试，共 9 tests OK。

## 3. 中央第三轮复测边界

- `third.sh` 使用中央临时 Nextcloud 34/SQLite/合成账号/临时队列/临时 W1 archive/Chromium 和
  W2 第三轮固定版本；不是生产 OIDC、NAS、集群或发布验收。
- W1 输出：
  - `PASS queue`
  - `PASS failure linked to manifest`
  - `PASS failure visible`
  - `FAIL failure in review`（W2 第三轮固定版本）
  - `FAIL list pagination for current UI`（W2）
  - `FAIL filter year` / `FAIL ledger year`（W2）
  - `FAIL filter publicationStatus` / `FAIL ledger publicationStatus`（W2）
- 退出 1 是中央综合断言未全过；本轮 W1 任务范围内新增的失败记录绑定已通过。未修改/降低
  W2 断言，不把对方未完成项记作通过。

## 4. 模拟范围与遗留风险

1. 本轮测试为合成队列/文件、临时 archive/backup 根和合成用户；未接真实 W2 队列、现场
   Keycloak/Nextcloud/NAS/备份设备。
2. 中央第三轮仍显示 W2 的 failure-in-review、分页、年份/发表状态筛选等未完成项，需 W2 修复
   后重新合流复测。
3. 失败记录的 `code` 目前为通用 `archive_failed`，W2 若需细分错误码需另行约定，且不得改变
   manifestSha/number/version 的严格匹配。
4. 失败文本对异常内容截断；没有读取/写入真实凭据、用户身份或生产文件。
5. 备份仍为同机临时双根模拟；真实独立域/加密/异机恢复未验证。

## 5. 回退

- 新版本仅增加失败记录归属信息，归档/回执/旧 `lab-papers-v1` 兼容行为不变；回退时停用新
  归档 timer、保留 archive root 和 queue，旧接收器可继续独立工作。
- 不删除失败记录、quarantine 证据、正式批次或回执；不覆盖旧版本/旧档案；不修改 Nextcloud
  应用、中央服务或现场挂载。
