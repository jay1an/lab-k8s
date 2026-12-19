# W4 R50 第三轮：Longhorn files 子目录与 DAV 启动校验

日期：2026-12-19。源码提交 **`ba38be02`**；起点 **`6a45fd8e`**。只读参考中央
`79567394`、`COORDINATOR-R50-LIVE-TRIAL.md` 与 `scripts/review/r50/`。本轮只改
`deploy/coder-candidate/r50/cloud/` 与本报告；未改中央脚本、W1/W2/W3 工作树、论文、
门户或其他对象，未操作集群、NAS、生产凭据或用户数据，未发布、未推送。

## 修复内容

### 实际 Deployment 生成器

- 交换 PVC 的 `volumeMount` 现在固定为：

  ```yaml
  name: exchange
  mountPath: /data
  subPath: files
  ```

- 服务参数从绑定值生成：`--expected-uid=<posix_uid>`、
  `--expected-fstype=nfs4`、`--expected-source=<volume_handle>`、
  `--expected-mount-root=/files`。生成器拒绝非 `nfs4` 预期或与本人
  `volume_handle` 不同的来源覆盖。
- 生成样例已重新生成：`examples/fixture-nc-1/plan.json` 和
  `examples/fixture-nc-1/manifests/` 中可见 `subPath: files`、上述四项参数和
  `service.mount` 记录。
- `verify` 额外检查 `subPath=files`、没有 `subPathExpr`、交换卷只挂一次且为
  `/data` 读写挂载、没有额外 init/ephemeral 容器、必需参数存在；缺失 `subPath`
  会被拒绝。generation/稳定 selector 契约保持不变。

### 服务启动校验

- 挂载门解析 `/proc/self/mountinfo` 的 `root` 字段，要求精确挂载点 `/data` 的
  `root=/files`。`root=/` 被识别为挂载卷根并拒绝；其它 root 也拒绝。来源必须包含
  本绑定 `volumeHandle`，fstype 必须为 `nfs4`。
- 挂载门后 `VerifyDataDirectory` 检查 `/data`：真实目录而非符号链接、属主 UID 为
  绑定 UID、权限恰为 0700（包括 setuid/setgid/sticky 位不得出现）。
- 服务显式拒绝以 root 启动，要求 `--expected-uid` 非零并与进程 EUID 一致；
  `--expected-fstype`、`--expected-source`、`--expected-mount-root` 必填。
- 保留不跳过、不放宽的清理遍历：`CleanupStaleTemps` 遇到不可读的
  `lost+found`/子目录直接失败；卷根会在清理前被挂载门拒绝，不会通过跳过
  `lost+found` 或放宽权限来继续。测试实际构造了 mode 000 的 `lost+found` 负例。
- 保留原有 auth/generation、TLS、路径遍历、symlink/FIFO、临时上传、撤权和回滚逻辑；
  没有以 root 或扩大权限运行。

### 与中央 live trial 的实测假设

中央 live trial 记录：以 UID 31011 将 Longhorn 卷根挂到 `/data` 时，清理遍历因卷根
`lost+found`（0:0、0700）拒绝访问；在卷内创建本人 0700 的 `files` 子目录，并把
工作区 `/exchange` 与 DAV `/data` 都设 `subPath=files` 后两端启动/写入
成功。Trial 中的手动 DAV 调用还传入了 `--expected-fstype=nfs4` 与
`--expected-source=<PV volumeHandle>`。

本轮据此实现的启动假设是：Longhorn RWX NFSv4 的 `subPath=files` 在容器 mountinfo
中表现为 fstype 为 `nfs4`、`root=/files`、source 含本人 volumeHandle；卷根挂载则
`root=/`。live trial 已证实 subPath 能成功启动及手工 fstype/source 参数可用，但
该次脚本没有记录完整 mountinfo 行；`root=/files` 的字段值因此是**本轮明确的实测
假设**，由合成 mountinfo 测试覆盖，真实节点字段仍待统筹复核。若实际字段为不同的
等价形式，不能通过跳过 root/属主/权限检查解决，应按实际 mountinfo 重新评审。

## 验收结果

命令：

```bash
set -euo pipefail
cd /home/jay1an/coder/worktrees/w4-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd deploy/coder-candidate/r50/cloud && bash test-local.sh)
git diff --check 6a45fd8e HEAD
```

- `test-local.sh` 退出 **0**：Python **16 tests OK**、耗时 **52.026s**；Go 测试在脚本中
  通过。
- 独立 `go test ./... -count=1` 退出 **0**；`go test ./internal/exchange -v` **15 个
  Go 测试全部 PASS**；`go vet ./...` 退出 **0**；`gofmt -l` 无输出。
- Nextcloud 临时隔离测试：双向写入通过；一次性工作区写入进程退出后，Nextcloud 仍
  读到最后的文件；未手工 scan 的首次读取为 200；显式 refresh 为 **0.251 秒**；
  撤销 generation 后 health 503、旧挂载访问非 200、删除入口后 PVC 数据保留；
  rollback 后重挂成功。
- 新增负例实际运行并通过：
  - mountinfo `root=/`（卷根）拒绝；
  - 缺失挂载、错误 fstype/source、错误 `root`、错误 UID/权限拒绝；
  - 服务二进制对 root mount、0755 数据目录、`ext4` 本地文件系统替代均退出非零；
  - 不可读 `lost+found` 不被跳过，清理失败；
  - 缺失 `subPath` 的 manifest 被 `verify` 拒绝。
- 本地 `git diff --check 6a45fd8e HEAD` 在报告提交后最终复跑，退出 **0**。
- 本轮按任务要求未运行跨工作树组合；该组合由统筹在 W1/W3 第三轮完成后统一执行。
  因此未声称通过 W3 第三轮的真实 subPath 准入、W1 第三轮初始化或完整四 worker 联调。

## 对接产物

- [`examples/fixture-nc-1/manifests/deployment.yaml`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/manifests/deployment.yaml)：
  `subPath: files`、mount/root/fstype/source/UID 参数、代次标签。
- [`examples/fixture-nc-1/plan.json`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/plan.json)：
  `service.mount` 与 stable selectors。
- [`tools/exchange_ctl.py`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/tools/exchange_ctl.py)：
  真实 subPath/参数生成与 verify。
- [`internal/exchange/mount.go`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/internal/exchange/mount.go)：
  mountinfo root/fstype/source、目录 UID/0700、root 启动拒绝。
- [`tests/test_http.py`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/tests/test_http.py) 与
  [`tests/test_nextcloud.py`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/tests/test_nextcloud.py)：
  负例与停工作区读取回归。

## 未测项

- 真实 Kubernetes 中 Longhorn NFSv4 `subPath=files` 的完整 mountinfo 行（尤其
  `root` 字段）、真实节点上以绑定 UID 运行的 `files` 0700 属主/权限和 fsGroup 行为。
  live trial 证实了 subPath 启动和 files 0700，但未记录完整 mountinfo；新服务已拒绝
  root/错误属主/权限/本地替代，仍需现场复核。
- 真实 W3 第三轮 subPath 准入、W1 第三轮 `files` 初始化、W1/W2/W3/W4 四树完整
  组合；本轮未改这些工作树，跨树验收由统筹执行。
- 真实 Nextcloud CA/数据库/凭据、真实工作区 Pod 删除/恢复、真实卷满、备份恢复、
  NetworkPolicy 和跨节点一致性；Nextcloud 测试仍是临时 SQLite、临时 CA、合成
  `nc-1`/`nc-2`、回环端口与一次性工作区写入进程。
- 真实镜像构建/部署和 root 进程测试：用 Go 单测与实际服务二进制负例验证校验逻辑；
  未在真实集群以 root 启动（服务代码主动拒绝，不执行该路径）。
- W1 初始化/备份、W2 契约与 W3 工作区模板的第三轮实现细节不在本轮改动范围；本报告
  只声明 W4 子目录 manifest、服务门限与隔离回归。

## 回退步骤

1. 若需撤回本轮代码，回退 `ba38be02`（再回退本报告提交）恢复第一轮 `/data` 挂载
   生成，但新 W3 第三轮会要求 `subPath=files`，不能把旧 W4 manifest 与新 W3 准入
   混用。保留 PVC/PV、`files` 数据与 W1 备份，不删除卷。
2. 现场异常时先停止 DAV 写访问：撤销 generation、删除 Nextcloud external storage
   与本人 DAV Deployment/Service/NetworkPolicy；保留卷根和 `files` 供检查，不以
   root、跳过 `lost+found` 或放宽遍历作为临时绕过。
3. 若真实 mountinfo 与本轮假设不一致，保持 fail-closed，先取得实际 root/fstype/
   source/UID/0700 证据并重新评审校验；不得先改成允许卷根或本地替代再上线。
4. W1 仍负责 `files` 的本人 0700 初始化与独立备份；W2 仍负责身份/撤权/generation；
   W3 仍负责工作区 `/exchange` 挂载与准入。未实现或未测的部分按各自任务验收，不在
   W4 内放宽。
