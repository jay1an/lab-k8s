# W4 R50 第十四轮：正式试点 DAV 资源请求对齐 LimitRange

日期：2026-12-20。源码提交 **`187ec895`**；起点 **`89f018a8`**。中央只读参考
`00c8d3a7`、`AGENTS.md`、`CONTRIBUTING.md`、`docs/STATUS.md`、
`COORDINATOR-R50-PILOT-14.md`、`scripts/review/r50/minimum14.py`。只修改
`deploy/coder-candidate/r50/cloud/` 与本报告；未改中央、其他工作树、W1/W2/W3、
模板、论文、门户、LimitRange 或准入，未 sudo、未访问真实集群/数据库/NAS/账号/
凭据，未发布或推送。

## 1. 资源修正

- `tools/exchange_ctl.py` 明确定义正式试点的 LimitRange 最低值
  `cpu=100m`、`memory=128Mi`，并生成 DAV：
  - `requests`: `cpu=100m`、`memory=128Mi`、`ephemeral-storage=64Mi`
  - `limits`: `cpu=250m`、`memory=256Mi`、`ephemeral-storage=128Mi`
- 生成与 `verify` 共用同一组常量：实际 Deployment Pod 模板的 requests/limits
  逐项精确比较。旧的 `50m/64Mi`、低于最低值的 `99m`、ephemeral `63Mi` 和越界
  limits 都会失败；没有降低 LimitRange、扩大 limits、改变准入或放宽权限。
- 双人示例 `examples/fixture-nc-1/manifests/deployment.yaml` 已同步到新 requests；
  单账号 `render_single` 使用同一生成器，测试直接读取其生成的 Deployment 模板。
  仓库现有单账号示例是 ready record/expected/options（没有静态 manifest 示例）；
  新增单账号测试覆盖生成后的实际 Pod 模板。
- 原 Go 镜像摘要、绑定/定向访问逻辑、原 Go 服务、hostNetwork、权限和默认关闭状态
  均未改动；没有更换镜像摘要。
- bootstrap 清单不在 W4 的允许修改范围（属于 W1/ Runtime 侧），本轮没有触碰。
  正式 `minimum14.py` 同时检查 bootstrap 和 DAV；W4 只保证 DAV 这一份满足实际
  `cpu=100m/memory=128Mi` 最低值和统一 limits。

## 2. 测试

- `test_exchange_ctl.py` 现在读取生成的 Deployment 与 `examples/fixture-nc-1`
  示例，断言 requests 为 `100m/128Mi/64Mi`、limits 为 `250m/256Mi/128Mi`，并逐项
  拒绝旧规格、低于最低请求、低于 ephemeral 请求和越界 limits。
- `test_single_account.py` 新增单账号生成的 Deployment 实际资源断言，并验证
  `verify_single` 对旧请求和越界 limits 返回失败。
- 全量 `test-local.sh`：**75 tests OK**，耗时 **160.295 秒**；Go package 测试通过；
  `go vet ./...` 退出 **0**；全量 app PHP `php -l` 通过；
  `git diff --check 89f018a8 HEAD` 无输出。
- 原 R50-13 中央 `single12.py` 继续 **4 tests OK**。
- `minimum14.py` 只按任务要求阅读，未在本 Worker 执行（它读取真实集群 LimitRange
  并要求现场验收）；本轮新增测试复现了同一 DAV 请求/limits 断言。

## 3. 提交与结果

- 代码：`187ec895`（`R50-14: align DAV requests with pilot LimitRange`）。
- 报告提交：本文件所在提交。
- 验证命令：

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint
cd deploy/coder-candidate/r50/cloud && bash test-local.sh
python3 -IB -m unittest discover -s tests -p "test_exchange_ctl.py" -v
python3 -IB -m unittest discover -s tests -p "test_single_account.py" -v
```

## 4. 未覆盖事项

- 未执行真实集群的 `minimum14.py`、LimitRange 查询、准入 dry-run、Runtime/Policy
  发布或实际 Pod 创建；这些由统筹现场验收。W4 的 tests 使用固定最低值
  `cpu=100m/memory=128Mi` 和统一 limits 做源码级断言，不能替代现场 LimitRange。
- bootstrap 资源由 W1/Runtime 范围修改；如果 W1 不更新 bootstrap，中央 `minimum14.py`
  仍会按设计拒绝 bootstrap。W4 没有修改其文件。
- 未在真实 Nextcloud/集群、真实 Secret/账号/凭据、真实签名镜像、真实授权和备份
  恢复上验证；没有修改或操作已存在的交换卷、绑定、代次或工作区。
- 没有新增静态单账号 manifest 示例；单账号生成文件的资源断言由测试覆盖。双人
  静态示例和两者生成器已同步。

## 5. 回退方式

1. 代码回退：`git revert 187ec895` 并回退本报告提交。回退会恢复旧的
   `50m/64Mi` 请求，当前正式 LimitRange 会再次拒绝；因此不要在有待启动 DAV 时
   回退后直接 apply。
2. 本轮没有修改任何真实集群对象、LimitRange、Runtime、Policy、镜像、卷或绑定；
   回退只影响 DAV 生成清单。保留原 Go 镜像摘要、绑定、定向访问和既有
   `nextcloud-mount.json`。
3. 如果现场需要暂时停止，按既有清退/暂停流程停止，不删除 Retain 卷、不清空
   `nextcloud-mount.json`、不降低 LimitRange、不绕过准入；恢复时应使用已对齐的
   requests 和原 limits。
