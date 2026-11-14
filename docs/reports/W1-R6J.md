# W1 第六轮联合报告：完整三 provider 运行包与 DB 指纹

- 分支 `worker/w1-round6-joint`，基线 `coordination-round6-joint-review-v1`（`7ebe39a`）
- 提交 `498c976`（本报告提交在其后）
- 源码 ref：`7ebe39a4b07be889c459b5304f3105ba2f87d3e8`
- 未执行 root、镜像构建/推送/导入、集群写、真实 PG18.6 备份/恢复；旧包 `/tmp/r6f-pack` 保留

## 1. 组件构建（普通用户，Go 1.x/工具链）

| 组件 | 路径 | SHA-256 |
| --- | --- | --- |
| lab-policy | `/home/jay1an/coder/target-r6j/bin/lab-policy` | `6f685a58…280b1c` |
| lab-policy-helper | `/home/jay1an/coder/target-r6j/bin/lab-policy-helper` | `04c5306e…be9ad` |
| lab-runtime | `/home/jay1an/coder/target-r6j/bin/lab-runtime` | `f38c15be…384634` |
| lab-resources | `/home/jay1an/coder/target-r6j/bin/lab-resources` | `8219ca34…254d0` |

全部 `GOPROXY=off GOFLAGS=-mod=mod`，从 `services/lab-*` 构建；未编译上游 Coder。

## 2. 完整运行包

组装受控 mirror：`toolchain/provider-mirror`（coder 2.20.0、kubernetes 2.38.0）
+ `/tmp/tf-mirror`（external 2.3.4），写入 `/home/jay1an/coder/target-r6j/mirror`。

```sh
python3 deploy/platform/runtime/build-pack.py --candidate \
  --official-coder-sha256 5f21f1f1…91859 --source-ref 7ebe39a \
  --coder snapshot/.../coder --terraform toolchain/bin/terraform \
  --helper target-r6j/bin/lab-policy-helper --providers target-r6j/mirror \
  --require-providers coder,kubernetes,external \
  --output /home/jay1an/coder/target-r6j/pack \
  --image-ref registry.lab.internal/coder-runtime:r6j
# exit 0；包内 3 provider、4 个 bin、terraformrc、Dockerfile、SHA256SUMS、manifest
python3 deploy/platform/runtime/build-pack.py --verify /home/jay1an/coder/target-r6j/pack
# exit 0, ok=true, problems=[]
```

- 压缩包 0644、provider ELF 0755；verify 检查必填集合、哈希、执行位、terraformrc、
  未登记/缺失文件、Dockerfile COPY。
- **用包自身 mirror** 离线 `terraform init -backend=false`（coder+kubernetes+external）
  exit 0，`terraform validate` exit 0。
- 篡改副本：改 terraformrc、去 provider ELF 执行位、缺/增未登记文件均 exit 1；
  正向包最后保持 verify exit 0。
- 镜像仍未构建：`built=false`、无 image digest；不需要宿主 socket。

## 3. DB 恢复比较器（真正实现）

`deploy/platform/postgres/db-verify.py --fingerprint --psql … --dsn-a … --dsn-b …`：
对 users/workspaces/templates/template_versions/workspace_builds/files 计算
行数 + 每表 ID/关联/关键值（含 password_hash）聚合 MD5 摘要，输出仅差异定位。

合成隔离 PG16 实测：

- 两份相同数据（6 表）：exit 0，`ok=true`，problems=[]
- 仅把 users.id 换成另一 UUID（行数不变）：exit 1，
  `users.id: digest differs`；未输出真实行/hash/凭据

真实 PG18.6 dump/restore 与现场仍不执行。

## 4. PVC 与文档

运行包 PVC 统一为 `lab-coder-official/lab-platform-runtime`，PV `claimRef` 同步，
`ReadOnlyMany`、Retain、UID1000 只读挂载；控制节点 local PV + W3 toleration 由 W3 负责。
README/manifest 已补 mandatory 参数示例、三 provider、组件 ref 与 `built` 状态。

## 5. 阻塞/待联合

1. 镜像构建、digest 回填与节点导入由统筹/联合验收完成；文件包已验证可用。
2. external provider 来自已核验 `/tmp/tf-mirror`；正式归档应保存其 zip 与 verified 记录
   （`target/review-round6-fixes/official-inputs/`）。
3. 真实 Coder 数据库备份/恢复、Secret/目录、NFS/Home 越限、PVC apply 均待联合验收。
4. 回滚：回退到 `coordination-round6-joint-review-v1`；删除新包目录即可，不删旧资产/PVC/数据。
