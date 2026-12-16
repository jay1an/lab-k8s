# W1 R46-02：归档审计漏报修复

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `2e6ff2ae`；源码/测试提交 **`361658d8`**；本报告另行提交
- 仅改 `deploy/platform/nextcloud/paper_archive/` 与本报告；无 sudo/现场/真实数据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
python3 -IB -m unittest discover -s deploy/platform/nextcloud/paper_archive/tests -p 'test_*.py' -v
git diff --check
```

```text
Ran 8 tests ... OK
git diff --check: clean
```

新增回归覆盖：

- 单独把回执 `totalBytes += 1`：`verify_archive()` 返回 `checked=1, ok=False`；
  `BackupAdapter` 不把该状态当成已验证备份（`backupStatus=unverified`）。
- 移走 `manifests/<paperId>/v1.json`：`verify_archive()` 返回 `checked=1, ok=False`；
  真正空库仍是 `checked=0, ok=True`。
- 删除事件/受保护清单后 verify 失败；`--rebuild-receipts` 只在正式批次校验通过后重建，
  并保留原 `archivedAt`；恢复后再次 verify 通过。
- 损坏正式批次后 verify/rebuild 均失败，不生成成功回执；受损派生记录先隔离到
  `quarantine/` 保留证据。
- 失败记录为 `failures/<paperId>/v<version>.json`（0440），包含 schema/status/code/
  message/reason/manifestSha256/attempts/at/number/retryable；成功重试清除该记录。
- 并发处理/恢复仍由进程内线程锁 + 文件锁串行化，重复处理为 idempotent。

## 2. 审计实现

- `verify_archive()` 改为以正式 `by-year/<year>/<advisorUid>/<paperId>/v<version>/` 批次为
  基准，反向核对：
  - 批次内 `manifest.json`、原始文件逐个字节/大小、受保护的 `manifests` 清单；
  - `index/<paperId>.json` 的版本号、摘要、导师、批次路径；
  - `events/<paperId>/v<version>.json` 的 schema/事件/编号/年/摘要/文件数/字节数；
  - `receipts/<paperId>/v<version>.json` 的 schema、status=archived、paperId、version、number、
    manifestSha256、fileCount、totalBytes、archivedAt；
  - `archivedAt` 必须是带时区的 UTC 时间（现有形式带微秒与 `+00:00`），不早于审批时间、
    不超前于当前时间，并与 event/index 时间一致；
  - 扫描受保护清单、回执、事件、索引的孤立派生项；有 orphan 或缺失即 `ok=False`。
- `checked` 统计实际发现的正式批次数；空库无批次、无派生项时 `checked=0, ok=True`，缺少
  protected manifest 不会伪装成空库。
- `rebuild_receipts()` 仅从通过 verify 的正式批次重建派生文件，损坏/缺失派生记录会先隔离
  到 `quarantine/`，不得无证据覆盖；保留最早有效的原归档时间。
- `BackupAdapter` 依赖 `verify_archive`，任何 audit 问题都使备份状态为 `unverified`，不会
  以 `simulated`/`verified` 记录成功。
- W2 fixture：
  - `fixture/receipt.example.json`：`archivedAt` 使用
    `2026-12-16T05:00:00.123456+00:00`，并含全部 schema-2 回执字段；
  - `fixture/failure.example.json`：只读失败状态字段样例；
  - `fixture/README.md`：W2 负责兼容带微秒/偏移及整秒 `Z` 的时间读取，失败记录不是回执。
- 失败记录持续到该版本由校验通过的批次再次处理成功；失败/损坏证据与成功回执分离。

## 3. 真实/模拟边界与未完成项

1. 验证使用合成 queue、临时 archive/backup 根和合成用户；未接入真实 W2 队列、Nextcloud、
   Keycloak、NAS 或现场备份目标。
2. `archivedAt`、`approvedAt` 的时间校验按 UTC 偏移与当前时钟进行；现场时钟偏移/事务时间
   仍由统合环境复核。W2 必须按 fixture 读取规范化/微秒时间。
3. 备份仍为同机临时双根模拟；未验证真实独立故障域、加密目标、密钥引用或异机恢复。
   真实备份目标缺失/同域/同设备返回 unverified 的行为已保留。
4. 8 MiB 大文件、并发恢复和 quarantine 证据只在本机文件系统验证；真实大文件、NFS 断电/
   满盘和并发定时器待现场。
5. 未修改旧 `lab-papers-v1` 接收器、Nextcloud 应用、中央服务或现场数据；未安装/切换 timer。

## 4. 回退

- 该包只新增/修复 `deploy/platform/nextcloud/paper_archive`，不改旧接收器或旧档案；
  回退时停用新归档 timer、保留 archive root 与 queue；旧 `lab-papers-v1` 继续独立工作。
- 派生重建仅在正式批次校验通过后执行，损坏派生项有 quarantine 证据；失败状态不会生成
  成功回执。已归档正式批次和公共文件不删除、不覆盖。
