# 原 W3：仅修生产默认时钟空指针

沿原工作树 `/home/jay1an/coder/worktrees/w3-round6-joint`、原分支及 `5dd7459` 继续，不新开 worker/分支。R22G 的 producer、准入和租约改动已接受并合入中央；本次只补一个发布阻断。

`services/lab-runtime/internal/controller/home_task.go:22` 新增 `now := c.Now()`，但 `cmd/lab-runtime/main.go` 的正式 Controller 构造不设置 Now。测试 helper 全部注入 Now，所以原测试通过；正式配置了 StoragePolicy/WorkerID 时，无任务也会空指针崩溃。

请改用已有安全方法 `c.now()`；保留必要的零时间处理，不通过只在 main 注入 Now 掩盖库的默认配置问题，不改租约/Policy API/部署配置。

统筹已提供回归测试：`/home/jay1an/coder/development/services/lab-runtime/internal/controller/coordinator_r22g_clock_test.go`。复制到你的对应测试目录，运行应先失败：设置 `Now=nil`、正常 StoragePolicy 客户端与 WorkerID，调用 Home 任务处理；修复后应正常返回且实际 claim 一次。只访问本机 fake 服务，不接集群。请保留这条回归。

在 `services/lab-runtime` 运行：

```bash
GOTOOLCHAIN=local GOPROXY=off /home/jay1an/coder/tools/go/bin/go test ./internal/controller ./internal/admission -count=1
```

交最小修复 ref 和简短 `docs/reports/W3-R22H.md`。不 sudo/SSH/真实 API/库/Secret/NAS/用户文件，不下载/构建镜像，不重跑旧矩阵，不覆盖中央操作器。W1/W2/W4 无任务，W5 无需新一轮；统筹直接复测后只构建一个 Runtime 镜像，续接已经授权的两个现有 Home 和 CPU/手动备份试点。
