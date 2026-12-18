# W1 R49：独立交换存储候选、校验与恢复

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `2bf7cf97`；源码/测试提交 **`f58a21b3`**；本报告另行提交
- 仅新增 `deploy/platform/exchange/` 与本报告；未执行现场脚本、未操作集群/NAS/账号/凭据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage/deploy/platform/exchange
python3 -IB -m unittest discover -s tests -v
python3 -IB cli.py --bindings fixture-bindings.json --server 192.168.1.201 \
  --clients lab-t4-01 lab-t4-02
git diff --check
```

```text
Ran 3 tests ... OK
cli.py 生成 candidate JSON（默认 enabled=false，PV/PVC 静态绑定）
git diff --check: clean
```

测试覆盖：

- 默认关闭的静态候选：PV `Retain`、空 StorageClass、静态 claimRef、ReadWriteMany、NFS 源路径
  只为 `/exports/exchange/<storage_id>`；未启用时 verifier 即使收到完整证据也 `publishable=false`；
  启用且证据全通过时 `publishable=true`。
- UID 合并（两个 storage 同 POSIX UID）、root/99 UID、`/nas` 路径、父目录 export、`all_squash`
  均拒绝。
- verifier 缺证据（如 quota）返回 `unverified` 并阻止发布；failed 网络证据阻止发布；
  quota 限制不一致、满盘错误码/残留不满足也阻止发布。
- 备份 vault：临时根中嵌套中文文件备份→删除源→恢复后逐字节/摘要校验通过；恢复给其他
  binding（错人）拒绝；已有目标拒绝覆盖；其他 binding 删除备份拒绝。

## 2. 候选与校验实现

- `contract.py` 校验共享契约 `storage_id`（32 位小写 hex）、`coder_uuid`、`nc_uid`、
  `posix_uid`、`enabled`、`generation`；所有标识唯一，普通 UID 保留，禁止 0/99；默认生成
  `enabled: false` 的静态 PV/PVC 候选，只有显式 `--enable` 且 verifier 全通过才可发布。
- 每个 storage_id 一个 PV/PVC：
  - PV/PVC 名称由 storage_id 生成；`storageClassName: ""`；PV `claimRef` 精确静态预绑定；
    `persistentVolumeReclaimPolicy: Retain`；NFS v4.1、`nosuid,nodev,noexec`；ReadWriteMany。
  - NFS path 必须精确为 `<export_root>/<storage_id>`，拒绝 `/nas`、`/mnt/nas`、`/exports` 根、
    父目录、`..` 和多个子目录；不提供父目录旁路。
  - NAS 配置要求 `root_squash`（拒绝 `all_squash`/`no_root_squash`）、显式 compute nodes
    client allowlist、UAT 普通 UID 保留。`CHECKLIST.md` 给出只读核对命令、配额/满盘/网络/
    备份/恢复/保留/回退项目。
- `verify.py` 任一检查缺证据→`unverified`、明确失败→`failed`，两者都使 `publishable=false`；
  只有全部证据 verified 且候选启用才可发布。检查涵盖 NAS 导出、两 UID 互拒/root 拒绝、
  其他节点限制、工作区到 111/2049 不可直达、配额 EDQUOT、满盘 ENOSPC 无残留、备份摘要、
  错人/覆盖拒绝和单用户不能删他人备份。
- `backup.py` 为隔离备份 vault：按 binding 记录、流式 SHA-256、恢复错人/覆盖拒绝、删除
  归属校验；不接触真实备份设备。
- `cli.py` 可执行生成；`fixture-bindings.json` 为无敏感合成样例。

## 3. 模拟边界与未验证项（阻止发布）

1. 所有测试均为本机临时目录、合成 binding、合成 evidence；没有执行 NFS 导出、Pod、真实
   UID 切换、集群、NAS、真实账号或凭据，也没有执行中央 `exchange_probe.py`。
2. 真实 NAS 是否保留 64001/64002 普通 UID、`root_squash` 是否真正限制 root、其他节点是否
   拒绝、工作区是否无法直达 111/2049，均需现场验证；未验证时 verifier 不发布。
3. 配额/EDQUOT、满盘/ENOSPC 无残留、单用户误删/备份恢复的真实文件系统语义未验证。
4. 独立备份故障域、加密目标、密钥引用和异机恢复未核实；备份 vault 仍是本地模拟，不是
   现场备份成功。
5. W2 尚未提供真实 binding 输出；本包只用合成 binding，真实联调依赖 W2，不能据此生成
   现场 PV/PVC 或开放 `/exchange`。
6. 现有 `/nas` 导出与网盘/公共库/个人盘/旧档案均未改动；当前建议在 NAS 无法满足隔离时
   退到服务端受控导入导出。

## 4. 联调依赖与回退

- 联调依赖 W2 提供稳定的 storage_id/coder_uuid/nc_uid/posix_uid/enabled/generation 绑定，
  以及中央收集的 NAS/节点/工作区网络/配额/备份 evidence；只有 verifier 全部 verified 后
  才允许启用候选。`/exchange` 尚未挂载，旧 `Documents`/home 未移动。
- 回退：保持/恢复候选默认 `enabled=false`，不创建 PV/PVC 或删除/卸载未启用对象；若已部署
  新候选，先停止写入/卸载新交换挂载，保留 NAS 导出、备份和个人数据，再删除仅本轮新增的
  exchange 对象。不得删除现有 `/nas`、网盘、公共库、个人盘、旧档案或用户文件；不修改现有
  UID 映射/全局导出。
