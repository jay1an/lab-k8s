# W3 R50 第三轮 · Longhorn 子目录挂载

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `2477e212` |
| 源码提交 | `1b246759` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R50-EXCHANGE-03.md` |

只修改 `services/lab-runtime/internal/admission`、`deploy/coder-pilot/workspace/main.tf`
及 R50 模板测试，另写本报告。未改中央脚本、其他工作树、线上配置、NAS 或用户数据。

## 修复

- `VolumeMount` 解析新增 `subPath` 与 `subPathExpr`，避免准入只看 `mountPath` 而漏掉
  Longhorn 卷根挂载。
- 工作区 `/exchange`：
  - exchange claim 必须恰好声明一次、由普通主容器挂载一次；
  - `mountPath=/exchange`、读写、`subPath=files`；
  - 拒绝空 subPath、其他 subPath、`subPathExpr`、重复挂载、额外容器挂根、其他位置
    再次挂载、init/ephemeral 挂载；
  - 拒绝其他卷占用 `/exchange`（本地 emptyDir/其他卷替代）；
  - 保留 storage-id/generation、UID/GID、pending/revoked、secret 卷拒绝。
- DAV `/data`：同样要求 owner claim 恰好一个主容器挂载、读写、`subPath=files`，拒绝
  错路径、只读、空/错 subPath、`subPathExpr`、重复、init/ephemeral、额外根挂载和
  其他卷替代；不增加根挂载例外。
- Terraform 工作区的 exchange `volume_mount` 增加 `sub_path = "files"`；测试同时断言
  `/exchange`、读写和 `subPath=files`。
- 保留 W1 初始化边界：普通工作负载和 DAV 发布账号都没有根挂载例外；`files` 目录由
  统筹在独立受控流程中初始化，W3 不创建或修改卷内根目录。
- 保留既有身份、代次、撤权阻断、Home/SSD/公共库默认关闭与旧用户行为。

## 验收

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH
export GOPROXY=off GOTOOLCHAIN=local
(cd services/lab-runtime && go test ./internal/admission ./internal/project ./internal/controller -run 'Exchange|R50' -count=1)
(cd deploy/coder-pilot/workspace && terraform fmt -check main.tf)
git diff --check 2477e212
```

结果：

```text
admission PASS
project PASS
controller PASS
terraform fmt -check main.tf PASS
go test ./... -count=1 PASS
git diff --check 2477e212 PASS
```

本地 provider 镜像/临时 `TF_DATA_DIR`：

```text
terraform init -backend=false    INIT=0
terraform validate               VALIDATE=0
terraform test -filter=tests/r50_exchange.tftest.hcl
  4 passed, 0 failed
```

另执行中央 `combine.sh TestR50CombinedNoMount`：`PASS`（仅验证已提交版本的缺挂载
负例；跨树完整联调由统筹执行）。

## 模拟与未验证范围

- 真实/本地已验证：Go JSON 解析、admission 负例、控制器与 project 原测试、Terraform
  解析/validate/mock plan；不是现场集群验收。
- 未连接真实集群、Longhorn、NAS、真实 W1 初始化、W2 Policy/helper 或 W4 DAV；未执行
  apply、真实卷根/子目录权限、实际 webhook 注册或运行中工作区撤权。
- W1 必须按共享约定创建每卷 `files` 目录（属主绑定 UID，0700）并保留根初始化审计；
  W4 的 DAV 清单必须显式 `subPath=files` 并保留 generation 标签；W2 helper 需提供
  `exchange_ready/claim/storage_id/generation`。这些真实对接结果由统筹固定版本复核。
- PVC/PV admission 代码已在树内，但前轮已记录的 webhook resources 覆盖仍需中央在
  部署清单中补齐；本轮未改中央 webhook/RBAC/发布身份。

## 回退

撤销 `1b246759` 及本报告提交即可回到上轮，再保留默认关闭的 `enable_exchange`。不会
删除现有交换 PVC、Longhorn 卷、Home、公共库或论文；若已产生真实卷，先保留卷和
`files` 目录，停止新挂载/DAV 并按 W1/W2 的受控回收流程处理。
