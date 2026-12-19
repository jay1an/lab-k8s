# W4 R50 第四轮：Longhorn NFSv4 现场挂载识别

日期：2026-12-19。源码提交 **`32ba1655`**；起点 **`15060fdf`**。只读参考中央
`66f76c96` 与 [COORDINATOR-R50-REVIEW-03.md](/home/jay1an/coder/development/docs/reports/COORDINATOR-R50-REVIEW-03.md)。
只改 `deploy/coder-candidate/r50/cloud/` 与本报告；未改中央脚本、W1/W2/W3、论文、
门户或其他对象；未操作真实集群、NAS、正式账号、凭据或用户数据，未发布、未推送。

## 根因与修复

第三轮把 Longhorn NFSv4 `subPath=files` 误判为 mountinfo `root=/files`。中央现场
复核给出真实行（只截短末尾挂载参数）：

```text
5484 5476 0:446 / /exchange rw,relatime - nfs4 172.21.65.149:/pvc-f4a948dc-a9ab-4a55-b2ad-83a1d044f0ae rw,vers=4.1
5695 5687 0:446 / /exchange rw,relatime - nfs4 172.21.65.149:/pvc-f4a948dc-a9ab-4a55-b2ad-83a1d044f0ae/files rw,vers=4.1
4507 4456 0:388 / /exchange rw,relatime - nfs4 172.21.229.120:/pvc-c162fe23-a0be-45c4-b484-3e5564de36f3 rw,vers=4.1
5300 5292 0:388 / /exchange rw,relatime - nfs4 172.21.229.120:/pvc-c162fe23-a0be-45c4-b484-3e5564de36f3/files rw,vers=4.1
```

实际 `subPath=files` 仍显示内核 `root=/`，差异在 NFS 来源路径多出 `/files`；卷根
则是来源只有 `/<volumeHandle>`。本轮修复：

- NFS 来源拆成 `host:/path`，校验非空 host 与绝对 export path。
- 只接受两种能唯一确认的语义：
  - `root=/` 且 NFS export path **精确等于** `/<volumeHandle>/files`；
  - `root=/files` 且 NFS export path **精确等于** `/<volumeHandle>`。
- 删除身份判断中的 `strings.Contains`；改用完整字符串相等。因此卷根
  `root=/` + `host:/<volumeHandle>`、前后缀碰撞、`..`/`.`、重复斜杠、尾斜杠、多一级、
  重复 `files`、错目录、错卷、错 fstype、无 `host:/path` 来源均拒绝。
- 同一挂载点必须只有**一条** mountinfo 记录；多条即使一条正确也按无法唯一确认拒绝。
- 保留正常表示 `root=/files` + `host:/<volumeHandle>`，并测试两节点实测行（挂载点
  从 `/exchange` 改为 `/data`）及对应卷根反例。
- 移除第三轮错误的 `--expected-mount-root` 参数、plan 字段和样例假设；生成器仅保留
  `subPath: files`、`expected_fstype=nfs4`、`expected_source=<volume_handle>`。
- 保留服务拒绝 root、`--expected-uid` 与进程/目录属主一致、目录恰为 0700、fstype
  nfs4、缺失挂载拒绝、不可读 `lost+found` 不跳过、失败不公开；generation/稳定
  selector、Nextcloud、默认关闭和撤权契约均未改。

生成样例已重新生成：`examples/fixture-nc-1` 仍为 `subPath: files`、本人
`expected-source` 与 nfs4，且不再含 `--expected-mount-root`。

## 验收结果

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd deploy/coder-candidate/r50/cloud && bash test-local.sh)
git diff --check 15060fdf HEAD
```

- `test-local.sh`：退出 **0**；Python **16 tests OK**，耗时 **52.184 秒**。
- 独立 `go test ./... -count=1`：退出 **0**；`go test ./internal/exchange -v`
  **17 个 Go 测试全部 PASS**；`go vet ./...` 退出 **0**；`gofmt -l` 无输出。
- Nextcloud 隔离回归：双向写入、一次性工作区进程退出后读取、撤销 generation、
  health 503、删除入口、PVC 保留、rollback 均通过；首次读取 200，显式 refresh
  **0.242 秒**。
- 新增负例实际运行并通过：
  - 两节点 `root=/` + `host:/<handle>/files` 实测形态接受；
  - 同一两节点行去掉 `/files`（卷根本身）拒绝；
  - 正常 `root=/files` + `host:/<handle>` 接受；`root=/files` 再带 `/files` 拒绝；
  - 错卷、前缀/后缀碰撞、路径 `..`/`.`、重复斜杠、尾斜杠、多一级、重复 `files`、
    错目录、错 fstype、无 `host:/path`、缺挂载、重复 mountinfo 记录均拒绝；
  - 实际服务二进制拒绝卷根挂载、0755 数据目录、`ext4` 本地替代；
  - 不可读 `lost+found` 导致清理失败，未被跳过。
- 本地 `git diff --check 15060fdf HEAD` 在报告提交后最终复跑，退出 **0**。
- 本轮按任务未运行真实双节点或跨工作树组合，也未改 W1/W3 第三轮状态；真实双节点
  复验与统筹组合仍由对口流程执行。

## 对接产物

- [`internal/exchange/mount.go`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/internal/exchange/mount.go)：
  双形态精确 NFSv4 source/root 识别、唯一挂载记录、fstype/source、UID/0700、root
  启动拒绝。
- [`internal/exchange/mount_test.go`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/internal/exchange/mount_test.go)：
  两节点实测行与卷根/路径混淆反例。
- [`tools/exchange_ctl.py`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/tools/exchange_ctl.py)：
  `subPath=files` 与 expected source/fstype 生成、校验；无错误的 expected-root。
- [`examples/fixture-nc-1/manifests/deployment.yaml`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/manifests/deployment.yaml)：
  `subPath: files`、代次标签、稳定 selector 与 NFSv4 参数。
- [`tests/test_http.py`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/tests/test_http.py) 与
  [`tests/test_nextcloud.py`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/tests/test_nextcloud.py)：
  启动负例、双向、撤权、回滚与停工作区读取。
- [`examples/fixture-nc-1/plan.json`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/plan.json)：
  `service.mount` 不再包含错误的 root 假设。

## 未测边界

- 未在真实集群/真实 Longhorn NFSv4 上重新运行新二进制；现场线索来自中央
  COORDINATOR-R50-REVIEW-03 的真实 mountinfo，本轮用这两节点行的合成夹具（挂载点
  改为 `/data`）回归，真实挂载和 W1 初始化仍由统筹双节点复验。
- 未运行 W3 第三轮 subPath 准入、W1 第三轮初始化及四工作树组合；本轮独立完成，
  不等待 W1，也未修改其目录。
- 未在真实 Nextcloud/正式账号/正式 CA 上验证；保留临时 SQLite、临时 CA、合成
  `nc-1`/`nc-2` 和本地回环测试。
- 未验证真实镜像构建、节点调度、卷满、备份恢复、NetworkPolicy 实际生效和 root
  进程运行（服务主动拒绝 root）；`files` 0700/属主/真实 fsGroup 行为仍需现场核验。
- W2 身份/generation、W3 工作区与准入、W1 备份/初始化的第三轮结果各自依据其提交
  和报告；本报告只覆盖 W4 的 NFSv4 形状识别与隔离回归。

## 回退方式

1. 代码回退：`git revert 32ba1655`（并回退本报告提交）恢复上一轮 mount 识别；但上一轮
   会把现场 `root=/` + 来源 `/files` 误拒，不能把回退版本直接用于真实双节点。
2. 现场异常时 fail-closed：撤销 generation、删除 Nextcloud external storage 和本用户
   DAV Deployment/Service/两条 NetworkPolicy，保留 `exchange-<storage_id>` PVC/PV、
   `files` 数据与 W1 备份；不删除卷，不以 root、跳过 `lost+found` 或放宽来源匹配
   绕过。
3. 若出现不同于两种已知语义的真实 NFSv4 行，停止部署并先补充现场 mountinfo 与
   唯一性证据，再按新语义评审；不得退回 `strings.Contains` 或允许卷根。
4. W1 仍负责本人 0700 `files` 初始化与备份，W2 负责身份/撤权/generation，W3 负责
   `/exchange` 与 subPath 准入；未实现或未测部分不在 W4 内放宽。
