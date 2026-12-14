# W2 R45：个人盘定时备份快照接收与本人查询

实现提交 `447cecb6`。契约与实现同交；未改现场、RBAC、周期或 Runtime 采集。

## 契约（快照）

`POST /internal/v1/storage/home/backups/observations`（storage role）每个请求是**一次扫描
的最终 Evaluate 快照**，不是逐对象上报，也不是原始 Longhorn 记录。

```json
{
  "owner_id":"UUID",
  "run_id":"scheduled:<job_name>:<backup_uid>|null",
  "job_name":"home-daily-<uuid-no-dash>",
  "pvc_uid":"PVC-UID",
  "volume":"current PV name",
  "state":"success|failed|no_new_data|unknown",
  "reason_code":"longhorn_backup_completed|longhorn_backup_failed|longhorn_reports_no_new_data|unknown",
  "observed_at":"RFC3339",
  "completed_at":"RFC3339|null",
  "backup_uid":"string|null",
  "backup_name":"string|null"
}
```

- success：run_id 必须 `scheduled:<job_name>:<backup_uid>`，backup UID/name/completed
  必填，completed ≤ observed；
- failed：reason 固定 `longhorn_backup_failed`，不透传原始 Longhorn 错误；
- no_new_data：reason 固定，不得带 backup/completed；
- unknown：run_id 可为空，绝不推进成功时间；
- owner Home 必须 READY；volume 必须等于 `homes.volume_name`（PV 名）；
  pvc_uid 必须等于 `homes.init_pvc_uid`；缺失/不匹配拒绝，不猜测归属；
- 旧 observed_at → 409 `stale_observation`；同刻同内容 → 200 `accepted:false`；
  同刻矛盾 → 409 `conflicting_observation`；新快照覆盖当前状态；
- 成功才更新 `last_success_at`，失败/无新数据/unknown 不清除也不推进。

响应：

```json
{"owner_id":"UUID","run_id":"...","accepted":true,"state":"success",
 "observed_at":"...","last_success_at":"..."}
```

## 本人查询增量

`GET /me/home/backup-settings` 新增：

```json
{"scheduled":{"state":"unknown|success|failed|no_new_data",
 "observed_at":null,"completed_at":null,"last_success_at":null,"reason_code":null},
 "last_confirmed_success_at":null}
```

- 无快照时 state=unknown、时间为 null，不从计划/单个 lastBackupAt 推断；
- `scheduled.last_success_at` 保留最近确认的定时成功，失败不清除；
- `last_confirmed_success_at` = max(手动 last_success_at, 定时成功)；
- 顶层 `last_success_at`、`active`、`latest` 语义不变；
- 不暴露 PVC UID、volume、job、backup UID 或原始错误。

## 实现

- 新迁移 `0031_home_backup_scheduled.sql`：按 owner 保存快照、last_success_at；
- `internal/store/scheduled_backup.go`：事务锁 Home、校验 owner/READY/volume/init PVC，
  快照顺序/幂等/冲突；
- `internal/httpapi/scheduled_backup.go` + storage 路由；
- `home_backup.go` 增加 scheduled/last_confirmed_success_at；
- 手动 claim/report、active/latest、顶层 last_success_at 不动。

## 测试

```bash
cd services/lab-policy
LAB_POLICY_TEST_DSN=postgres://labpolicy@127.0.0.1:55432/postgres \
  go test -count=1 -run 'R45|R21J|R22TwoNewMembers' ./internal/httpapi ./internal/store
# ok httpapi, ok store

cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
python3 -B -m unittest discover -s contracts/r45 -p 'test_*.py'
# 4 tests OK
```

中央 `check.sh replay cc498340 HEAD` 需要 W2 HEAD 已在中央对象库；当前 W2 HEAD 尚未合入，
无法按该命令解析。使用等价的中央 cc498340 Runtime + 本工作树 contracts/samples + 中央
`contract_test.go.txt` 在临时目录复跑：`TestR45ContractReplay` PASS，failed 缺完成时间与
success 合并为同次扫描时 `state=unknown/ambiguous_run_order`；独立快照顺序由 Policy 接收
逻辑处理。

覆盖：未上报、重复、旧快照、同刻冲突、换盘/volume、init PVC 缺失/不匹配、成功/失败/
无新数据/unknown、手动成功保留、storage 角色限制、错误脱敏。

## 未执行

未连接真实 Longhorn/卷/集群，未实现 Runtime 采集/HTTP 客户端，未部署或迁移现场；W3
需按此结构发送快照，W4 可消费 scheduled/last_confirmed_success_at，未知不显示为成功。

## 第十一次复审修订（`c3d8983f`）

- 快照严格绑定当前 READY Home：
  - `volume` = `homes.volume_name`（PV 名）；
  - `pvc_uid` = `homes.init_pvc_uid`；
  - 查询 JOIN `homes`，旧 PV/旧 PVC UID 的快照不参与读取、排序、幂等或 last_success；
  - 换盘后旧盘延迟重投被 volume 校验拒绝，新盘首次失败不继承旧成功。
- `job_name` 必须是 `lab-home-<owner UUID 去连字符>`；他 owner 任务名拒绝。
- 状态/run_id：
  - success 精确 `scheduled:<job>:<backup_uid>`；
  - failed 空或同 job 前缀；
  - no_new_data/unknown 必须空 run_id，且不带 backup/completed；
  - observed_at/completed_at 统一 UTC 微秒截断，数据库读回重试仍幂等。
- 公开 scheduled 字段不变，旧手动字段不变。

测试：

```bash
go test -count=1 -run 'R45|R21J|R22TwoNewMembers' ./internal/httpapi ./internal/store
# ok

python3 -B -m unittest discover -s contracts/r45 -p 'test_*.py'
# 4 tests OK
```

样例已改 `job_name=lab-home-<owner32>`、success run_id 同 job。W3 仍按一次扫描快照发送。
未接真实 Longhorn/集群，未部署。

## 第十二次复审修订（`c056fd49`）

- `HomeBackupScheduled` 查询改为 JOIN 当前 `homes`：
  - 仅 `status=READY`、非空 `volume_name`/`init_pvc_uid`；
  - 快照 `volume`/`pvc_uid` 必须等于当前绑定；
  - 换盘后、下一次上报前立即 GET 即按“无定时记录”返回，不等写入清理；
  - 旧快照不参与 last_success/顺序/幂等。
- failed 状态：
  - 带 `backup_uid` 时 run_id 必须精确 `scheduled:<job>:<backup_uid>`；
  - 无 backup_uid 时 run_id 必须为空，不构造不可信 ID。
- 新增 `TestR45BindingSwitchHidesOldSnapshot`：旧盘成功 → 仅换 init PVC 或同时换 PV/PVC，`HomeBackupScheduled` 立即为 nil。
- 时间仍统一 UTC 微秒；旧手动字段、同盘失败保留成功不变。

测试：

```bash
go test -count=1 -run 'R45|R21J|R22TwoNewMembers' ./internal/httpapi ./internal/store
# ok

python3 -B -m unittest discover -s contracts/r45 -p 'test_*.py'
# 4 tests OK
```

中央 `check.sh replay` 仍受 W2 HEAD 未合入中央对象库限制；等价 W3 Runtime 回放已通过。
