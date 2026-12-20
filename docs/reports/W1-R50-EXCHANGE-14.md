# W1 R50-14：正式试点初始化资源修正

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `682a62d3`；源码/测试提交 **`1b1d9a23`**；本报告另行提交
- 仅改 `deploy/platform/exchange_longhorn/` 与本报告；无 sudo/真实集群/数据库/NAS/账号/凭据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
cd deploy/platform/exchange_longhorn && python3 -IB -m unittest discover -s tests -v
git diff --check 682a62d3
```

```text
Ran 8 tests ... OK
git diff --check 682a62d3: clean
```

新增/更新回归：

- Pod 生成的 requests 严格为 CPU 100m、memory 128Mi、ephemeral-storage 64Mi；limits 为
  CPU 250m、memory 256Mi、ephemeral-storage 128Mi。
- CPU 请求 50m、内存请求 64Mi 均被 `validate_pod_plan` 拒绝；limits CPU 调高到 500m 也被
  拒绝。
- 合成 `tests/bootstrap-pod.example.json` 已更新为现场 LimitRange 对应值。
- 原有绑定/真实卷观察、身份、初始化、镜像摘要、无 command 覆盖、加密备份、独立锚点、
  连续快照、隔离恢复和权限测试全部通过。

## 2. 修改

- `bootstrap.py` 提取统一资源规格 `RESOURCE_REQUESTS`/`RESOURCE_LIMITS` 和
  `resources_spec()`：
  - requests：`cpu=100m`、`memory=128Mi`、`ephemeral-storage=64Mi`；
  - limits：`cpu=250m`、`memory=256Mi`、`ephemeral-storage=128Mi`。
- `pod_plan` 生成与 `validate_pod_plan`/`validate_resources` 预检使用同一规格；低于最小值或
  调高上限均拒绝。
- 未修改 bootstrap 镜像、`bootstrap_entry.py` 或入口脚本；未调低 LimitRange、未绕过准入
  或放宽权限。
- 更新 `tests/bootstrap-pod.example.json`、README 与测试；保留 R50-05 的 nodeSelector、
  service links 关闭、owner/generation 标签、八个 args、无 command 覆盖及临时盘声明。

## 3. 未测范围

1. 本地临时测试与合成 Pod 清单；未连接真实 Kubernetes/Longhorn，未执行
   `scripts/review/r50/minimum14.py`（需现场 kubectl/真实 LimitRange）或创建真实 Pod。
2. 未修改 Runtime 配额/最低限制、LimitRange、准入策略或其他 worker；真实正式工作区的
   `--check-minimum`、双副本/共享管理器/UID/权限验收由统筹执行。
3. 未验证真实镜像摘要、调度、工作区残留、备份/恢复或现场账号；未启用任何开关。
4. 未重新制作 bootstrap 镜像或修改入口脚本；现场镜像构建仍由统筹完成。

## 4. 回退

保持候选默认关闭、不部署初始化 Pod；若已按批准窗口创建，先停止初始化/备份调度并保留
卷、备份和用户数据，仅移除本轮新增 exchange 资源；不删除或回滚 Retain 卷、旧 home、
`/nas`、公共库、论文、Documents 或用户数据；不改现有 UID/映射和准入权限。现场验收按
`minimum14.py`/统筹流程重新检查。
