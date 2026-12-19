# W1 R50-02：待绑定候选、观察交接与策略输出

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `a28d6aa4`；源码/测试提交 **`cf10b1e1`**；本报告另行提交
- 仅改 `deploy/platform/exchange_longhorn/` 与本报告；无 sudo/真实集群/NAS/账号/数据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH
export GOPROXY=off GOTOOLCHAIN=local
(cd deploy/platform/exchange_longhorn && python3 -IB -m unittest discover -s tests -v)
bash /home/jay1an/coder/development/scripts/review/r50/combine.sh \
  Joint.test_pending_only Joint.test_disabled Joint.test_observation
git diff --check a28d6aa4 HEAD
```

```text
exchange_longhorn unittest: Ran 3 tests ... OK
combine.sh:
  test_pending_only ok
  test_disabled ok
  test_observation ok
Ran 3 tests ... OK
pending-only CLI smoke: candidate --enable + verify --storage-id → exit 0,
policy_observation has the nine flat fields
git diff --check a28d6aa4 HEAD: clean
```

## 2. 修复与对接产物

- `contract.candidate` 现在只需 `binding`、`namespace`、`pending` 即可生成预绑定请求；
  `ready`/`revoked` 未来字段不再被要求。旧完整 fixtures 仍兼容并继续校验。
- PVC 新增：
  - `metadata.labels["lab.example/owner-id"] = coder_uuid`
  - `metadata.annotations["lab.example/exchange-storage-id"] = storage_id`
  保留原 storage-id、generation 和默认关闭注解。
- `verify` 复核 enabled、storage/coder/Nextcloud/POSIX 唯一性、当前 generation、绑定与实测
  PVC UID/PV claimRef UID/CSI volumeHandle/namespace/claim/副本节点/share manager；拒绝
  disabled、陈旧 generation、错人、缺失/畸形证据和 dry-run，不因异常跳过。
- 成功返回 `policy_observation` 九字段扁平结构，值严格对应中央 W2 样例；失败返回
  `policy_observation: null` 且 `publishable=false`，不作为可提交记录。
- CLI `verify --candidate --observation [--storage-id]` 从可信观察与 pending 候选自动推导
  ready；不要求操作者预填未来 PVC UID/volume_handle。无 `--ready` 也能运行；`--storage-id`
  用于多对象候选消歧。候选/观察/输出仍是本地 JSON，不自动发布。
- 保留既有 AES-256-GCM 分块加密备份/恢复、14 份保留、30 小时检查、错人/覆盖/错密钥/损坏
  块/续跑件拒绝、历史 generation 显式授权和全部旧测试。
- 接口样例仍为 `tests/fixtures.json`、`tests/observation.example.json`；PVC 约定与
  policy_observation 已写入 `README.md`，供 W2/W3/W4 读取。

## 3. 模拟与未测边界

1. 所有测试为本地临时目录、合成 fixtures/observation；`combine.sh` 用中央临时组合和 W2/W3/W4
   当前提交运行指定 W1 断言，不代表真实调度或现场验收。
2. 未连接 Kubernetes/Longhorn、真实 PVC/PV/CSI/Ready、双节点调度、share-manager、真实
   namespace/quota；not-yet-observed 记录不会生成 policy_observation。
3. 未连接真实 Nextcloud/W2 授权、W3 工作区配额/挂载、W4 DAV/网络隔离；W1 只输出 JSON 契约，
   不执行现场对象创建或发布。
4. 加密备份未连接现场 NAS/独立故障域、真实密钥管理/轮换、14 份调度和 30h 告警；测试密钥
   仅为临时随机值。
5. 默认关闭仍保留；现有 home、R49 NFS、公共库、论文、Documents、旧用户和其他 worker 文件
   未改动。

## 4. 回退与依赖

- 依赖 W2 真实 pending/授权、W3 卷配额/工作区和 W4 服务/网络策略；只有 W1 `verify` 输出
  `publishable=true` 与 policy_observation 后才可供 W2 提升 ready，不能把合成样例当现场。
- 回退：不下发候选对象，保持 `enabled=false`；若后续批准窗口已创建，先停写并卸载新卷/入口，
  保留卷、备份和用户数据，仅删除本轮新增 exchange 对象；不删除旧 home、`/nas`、公共库、
  论文、Documents 或旧 R49 资源，不修改现有 UID/映射和调度。
