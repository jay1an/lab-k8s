# W1 第六轮修订报告：完整运行包与数据保全

- 分支 `worker/w1-round6-fixes`，基线 `coordination-round6-review-v1`（`b6fc8e2`）
- 提交 `ae4428b`（本报告提交在其后）
- 未执行 root、镜像构建/推送/导入、集群写、server dry-run、真实备份/恢复/迁移

## 1. 候选准入（不再只查前 4MiB）

`deploy/platform/runtime/build-pack.py` v2：`--candidate` 必须带
`--official-coder-sha256`，校验**完整 SHA-256**、大小 >1MiB、ELF amd64；`/bin/true`、
stub、hash 不匹配或含 `+lab.` 的定制版全部拒绝。实测：

- 统筹 probe：`W1-reject-non-Coder-ELF` **passed**（exit 2，`/bin/true` 被拒）
- 官方 coder（SHA `5f21f1f1…91859`）可构建，`candidate=true`，`built=false`

## 2. 运行包内容与完整性

真实构建（helper 来自本 ref `services/lab-policy/cmd/lab-policy-helper`，Go 构建成功，
SHA `04c5306e…be9ad`）：

- 包内 11 个文件：`bin/{coder,terraform,lab-policy-helper}`、两个 provider
  （coder 2.20.0、kubernetes 2.38.0 zip）、`terraformrc`、Dockerfile、manifest、SHA256SUMS。
- `terraformrc` 固定挂载 `/opt/lab/runtime/providers`；Dockerfile COPY 与校验路径一致
  （`/usr/local/share/lab-runtime/bin/...`）。
- verify 实测：正常包 `ok=true`；把 `terraformrc` 改直连 → exit 1；把 provider zip
  chmod 0644/删除执行位 → exit 1；未登记/缺失文件与 hash 变化均失败。
- 用**生成包本身**离线 `terraform init -backend=false`（coder 2.20.0 + kubernetes 2.38.0）
  exit 0；`PATH=<pack>/bin lab-policy-helper` 可执行，缺 env 时 fail-closed（exit 1）。

## 3. 未完成/阻塞

1. **external provider 不在现有归档**：镜像/包默认要求 coder,kubernetes,external；
   本轮归档只有前两者，故实际构建用 `--require-providers coder,kubernetes` 并在此标注，
   不能伪造 external。需统筹提供固定版本 external provider 后重建。
2. 归档中的 `assets/coder-pilot/terraform/terraform` 是 **Mach-O arm64**，不能用于
   Linux 包；本轮用 `/home/jay1an/coder/toolchain/bin/terraform`（amd64 ELF），需在
   manifest 记录其来源 ref。
3. 镜像未构建：仅交 Dockerfile/context/步骤，`built=false`、无 image digest；W3/W4
   消费需统筹构建后回填 digest。
4. 真实 Coder 备份/恢复、Secret/目录创建、NFS 导出与 Home 越限未执行；PG18.6 现场恢复
   仍待联合验收。`JOINT-OPS` 已改为必须比对不可变 ID/关联/密码哈希摘要，行数相同不算
   通过，并写明停止条件与保留旧 emptyDir/PV 的回滚方式。
5. 运行包 PVC：`deploy/candidate-artifacts/runtime-pvc.yaml` 为静态 Retain/RO 示例
   （`/data/lab-platform/runtime-pack`），未 apply；读取 UID1000、无 StorageClass 也可审阅。

## 4. 回滚

回退到 `coordination-round6-review-v1`；未生成持久数据、未应用清单。删除临时包目录即可，
不删除旧资产、Home、PVC 或数据库。

## 5. 需统筹提供

external provider 固定版本与来源、Linux amd64 terraform 官方产物 ref、镜像构建/推送与
digest 回填、真实备份与恢复窗口。
