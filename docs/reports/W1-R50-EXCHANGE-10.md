# W1 R50-10：备份卷独立身份锚点

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `c970e255`；源码/测试提交 **`b4539a59`**；本报告另行提交
- 仅改 `deploy/platform/exchange_longhorn/` 与本报告；无 sudo/现场/真实账号/数据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
(cd deploy/platform/exchange_longhorn && python3 -IB -m unittest discover -s tests -v)
git diff --check c970e255
```

```text
Ran 8 tests ... OK
git diff --check c970e255: clean
```

新增关键回归：

- 同一基准卷、同一 `binding`，原观察 + 独立锚点通过；
- 仅把所有观察 UID/volumeHandle 从 65 同步改成 99，独立锚点仍为 65 时拒绝；
- 删除锚点拒绝（`StopEvidenceError`）；错锚点/错卷句柄拒绝；
- 撤权留存卷备份成功；无显式授权时隔离恢复拒绝，显式 `explicit+authorized` 且有 retained
  锚点时恢复成功；
- 两日/两快照、权限读取失败、工作区存在跳过、重试与 30h 告警仍通过；既有镜像/Pod、
  初始化、AES-256-GCM 加密/恢复、连续唯一快照测试保持通过。

## 2. 修复与接口

- `stop_evidence.validate` 新签名：
  `validate(observation, binding, source_path, anchor=None, ...)`；缺锚点直接拒绝。
  锚点为独立受控输入：
  - `source` 为 controlled single-account config / Policy ready / Policy retained；
  - 固定 storage_id、coder_uuid、nc_uid、posix_uid、generation、namespace、claim、pvc_uid、
    volume_handle；
  - 启用绑定要求 ready 锚点，禁用留存绑定要求 revoked+retained 锚点。
  - 观察与锚点分别校验后再比对，不把观察中的 UID/句柄当成锚点。
- `backup_once(..., anchor=...)`、CLI `backup --anchor`、定时入口
  `LAB_EXCHANGE_ANCHOR_FILE`、隔离恢复均传入并校验锚点；缺锚点拒绝。
- 撤权留存卷可备份；隔离恢复仅在 retained 锚点且显式 `explicit+authorized` 时允许，
  禁用当前绑定默认恢复仍拒绝。
- 受信边界：`collector`、`source.read_only`、挂载字段只是受信管理端观察声明，不能替代
  独立锚点，也不能证明实际挂载；本模块不停止工作区、不撤权、不写源。实际部署必须由
  受控管理端按样例生成观察和锚点，并限制采集权限。
- 新测试调用（供统筹更新 `edges09.py`）：
  ```python
  anchor = json.loads((platform / "tests/anchor-ready.example.json").read_text())
  stop_evidence.validate(obs, binding, path, anchor)
  ```
  替换卷的负例应继续使用基准锚点；留存卷使用 `tests/anchor-retained.example.json`。
- 新增样例：`tests/anchor-ready.example.json`、`tests/anchor-retained.example.json`；
  `tests/single-account-config.example.json` 指向独立 `anchor_file`，默认 `enabled=false`。
- 保留中央修正的 systemd 段落，并新增 `LAB_EXCHANGE_ANCHOR_FILE` 配置行。

## 3. 未测范围与风险

1. 本地测试为临时目录、合成 observation/anchor；没有真实管理端采集器、Kubernetes/Longhorn、
   UID 容器、真实 PVC/PV/CSI 或工作区/DAV 状态，不能证明现场采集器可信或时钟同步。
2. 独立锚点必须由受控配置/Policy ready/retained 记录写入；本模块无法防止调用方同时伪造
   锚点和观察，边界依赖管理权限和部署接线。现场真实挂载/读取权限仍需统筹验证。
3. 未在真实宿主机启用 systemd/备份调度；未验证真实 ProtectSystem、密钥/锚点挂载、异地
   目标、30h 告警投递或整卷恢复。
4. 当前中央 `edges09.py` 的旧三参调用会因缺少锚点被拒绝；需要按本报告更新为四参调用，
   未修改中央脚本。
5. 未改中央或其他 worker，未发布、未开通正式账号、未操作真实数据。

## 4. 回退

保持 `enabled=false`、`LAB_EXCHANGE_BACKUP_ENABLED=false`，不部署备份或调度；若已启用，
先停调度，保留卷、备份和用户数据，撤销新增 exchange 任务；只删除本轮新增文件和临时
密文，不删除旧 home、`/nas`、公共库、论文、Documents/用户文件或旧 R49 资源，不改现有
UID/映射。中央验收更新后按新锚点接口复跑。
