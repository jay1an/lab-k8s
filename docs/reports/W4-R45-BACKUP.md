# W4 R45：个人磁盘页显示定时备份结果

日期：2026-12-14。源码 **`71fce812`**。

## 类型与兼容

`HomeBackupSettings` 新增可选：

```ts
scheduled?: {
  state: "success" | "failed" | "no_new_data" | "unknown";
  observed_at?: string | null;
  completed_at?: string | null;
  last_success_at?: string | null;
  reason_code?: string | null;
} | null;
last_confirmed_success_at?: string | null;
```

旧接口无 `scheduled` 时显示“服务端尚未提供定时备份结果（旧接口）”；不得用计划、手动记录
或单个 lastBackupAt 推断成功。

## 页面

- “手动备份上次成功”保留原 `last_success_at` 含义；
- “整体上次确认成功”使用 `last_confirmed_success_at`；
- “定时备份结果”：
  - 最近一次 success/failed/no_new_data/unknown；
  - 检查时间 observed_at、成功完成时间 completed_at；
  - 定时上次确认成功；
  - 失败时保留上次成功，提示可重试；
  - 无新数据只说明未产生新备份，不更新成功时间；
  - unknown 明确“不表示成功”，不清除上次成功；
  - 自动关闭时显示“自动备份当前关闭”，不承诺新备份；
- 只显示成员可理解的状态，不展示 PVC UID、volume、job、backup UID 或原始错误；
- 刷新后服务端返回空 scheduled 会清空旧成功展示，不保留旧盘结果。

## 测试

`home-backup.test.tsx` 共 8 项，新增：

- 四状态；
- 定时/整体/手动时间分开；
- 失败保留成功、unknown 不推断成功；
- 首次无结果、旧接口、自动关闭；
- 刷新空值清空旧成功、失败后恢复成功。

本地 **168 passed / 17 skipped**；typecheck 0；生产构建通过。
中央 `check.sh portal 71fce812`：**18/18 通过**。

## 边界

W2 正在修换盘隔离，正式联调等固定提交；本轮仅用契约样例/合成测试。未改资料库、
未发布、未启用网络发送或真实定时任务。

## 第十二次复审：旧接口确认成功字段（`120e86b0`）

- `last_confirmed_success_at` 三种情况：
  - 字段缺失：显示“旧接口未提供；仅显示手动备份记录”，不显示“尚无已确认成功”；
  - 显式 `null`：显示“尚无已确认成功”；
  - 有值：显示服务端时间。
- 旧接口只有 `last_success_at` 的手动成功不再与整体确认成功文案矛盾；
- 保留四种定时状态、关闭提示、手动操作和刷新清空逻辑。

验证：

- 本地 `home-backup.test.tsx` 10 项通过；全部 **170 passed / 17 skipped**；typecheck 0；
  生产构建通过。
- 中央 `check.sh portal 120e86b0`：**18/18 通过**。
- 联合脚本：
  - 按中央 `HEAD` 会使用中央 152caf 的门户源码（未含本增量），门户回放失败；
  - 显式传 W4 `120e86b0` 时，门户回放 **16/16 通过**；联合命令整体仍因 W2 的
    Policy 反例退出 1，符合本轮 W2 待修状态。
