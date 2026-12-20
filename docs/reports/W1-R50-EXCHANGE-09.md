# W1 R50-09：单卷停写证据与备份准备

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `478bf955`；源码/测试提交 **`0c5539d1`**；本报告另行提交
- 仅改 `deploy/platform/exchange_longhorn/` 与本报告；无 sudo/现场/真实账号/数据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
(cd deploy/platform/exchange_longhorn && python3 -IB -m unittest discover -s tests -v)
git diff --check 478bf955
```

```text
Ran 7 tests ... OK
git diff --check 478bf955: clean
```

## 2. 实现

### 停写证据适配器

- 新增 `stop_evidence.py`，只读校验受信管理端最新观察：
  - schema/verified、stopped 或 snapshot 状态、可信 collector、UTC `observed_at` 且不超 300 秒；
  - 六字段绑定、namespace、claim、Pvc UID、volumeHandle、generation 与绑定一致；
  - PVC Bound/类/容量，PV claimRef UID、Retain、Longhorn CSI 和 volumeHandle，卷 healthy；
  - 工作区不存在、active pods 为空、DAV 已清退、重建被封住、无孤立写入者；只接受只读
    `files` 挂载；源必须为可读的只读 `files` 目录且 UID/卷句柄/路径匹配。
- 拒绝工作区/DAV/重建/孤立写入者、过期/未来/失败观察、错人、旧代次、换卷、错 UID、错挂载根、
  非只读源、权限读取失败；不主动停工作区、不撤权、不修改源。
- `execution.backup_once` 在加密前调用该适配器。撤权后仍保留的卷可在 `phase=revoked` 且
  `retained=true` 证据下备份（显式 `allow_disabled`）；当前禁用 binding 的恢复仍拒绝。
- `schedule/backup_entry.py` 遇到证据不足/过期输出 `executed=false,status=skipped,alert=true`
  并返回非零，不会停止工作区或撤权；普通日备失败不会产生新包。
- `execution.backup_status` 返回最后成功时间、保留数及 30 小时未成功的告警；`Vault.status`
  保留并输出 `last_success_at`。默认关闭配置样例为
  `tests/single-account-config.example.json`，完整证据样例为
  `tests/state-evidence.example.json`。
- 复用既有 AES-256-GCM 分块备份、独立受限密钥、隔离恢复和连续唯一快照；无新加密格式。

### 回归

- 工作区存在、DAV 未清退、重建未封锁、孤立写入者、可写挂载、证据过期、未来时间、非只读源、
  非 files 根、错误 UID、不可读源、换卷/换 PVC、enabled 期间 revoked 均拒绝。
- 权限读取失败拒绝且不留成功包；停写观察恢复后重试成功；同一目标/key 两次不同内容自动
  快照分别隔离恢复并校验内容。
- 撤权留存卷可备份、禁用恢复仍拒绝；30h 告警在逾期时触发；服务入口默认关闭及跳过路径均
  返回非零并报告 alert。
- 既有镜像/Pod、身份一致性、预检不产 ready、初始化、备份加密/损坏/错误密钥/保留 14 份/
  30h 检查及两次恢复测试全部保留通过。

## 3. 未测范围与风险

1. 全部为本地临时目录、合成 binding/observation/state evidence；未实际运行 Kubernetes、
   Longhorn、UID 容器、PVC/PV/CSI、真实 management collector、Nextcloud/DAV 或工作区停机。
2. 观察字段由受信管理端采集；本地测试不能证明现场采集器真实完整性、恶意管理端或时钟同步。
   真实证据过期、权限失败、撤权后留存卷备份和 30h 告警投递仍需统筹现场验收。
3. 未在真实宿主机启用 systemd 服务，未验证实际 ProtectSystem 写路径、密钥挂载、异地备份
   目标/保留或告警通知。
4. 未覆盖正在上传的 DAV 大文件的瞬间停写；本适配器要求在已确认无写入/重建封锁后的最新
   观察上执行，不能在写入未确认停止时宣称一致性。
5. 未修改中央服务、W2/W3/W4、旧 home、`/nas`、公共库、论文、Documents 或真实数据，未发布。

## 4. 对接与回退

- 对接：受信管理端需按样例提供最新 PVC/PV、工作负载/挂载和来源观察及 `collector`；日备
  仅在适配器通过后运行。撤权后的留存卷由 `phase=revoked, retained=true` 证据支持备份，
  恢复仍需现行授权。无法获得证据时调用方保留跳过和告警状态，不自动停学生工作区/撤权。
- 回退：保持 `enabled=false`、`LAB_EXCHANGE_BACKUP_ENABLED=false`；若已启用，先停调度并
  保留卷、备份和用户数据，撤销新增 exchange 任务；只删除本轮新增文件/临时密文，不删除
  旧 home、`/nas`、公共库、论文、Documents、用户文件或旧 R49 资源，不改现有 UID/映射。
