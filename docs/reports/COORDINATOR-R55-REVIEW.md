# R55 合流与发布准备

W2 修复与报告已合入 d09be295、6de085d9。中央 PG16 隔离回归 13 项通过，覆盖原先返回 400 的 CPU 登记、双 CPU 与 T4 发布、学生读取和未审核镜像拒绝。门户生产构建通过。连接刷新用例首次失败，全套复跑 195 通过、17 跳过，相关文件另跑三次均通过。

合流版 Chromium 预演使用候选静态资源和浏览器内目录，接入真实 Coder。两个 CPU 选项均在官方创建表单正确选中。R44 实建 VS Code，确认参数、镜像、Agent 连接，已删除并核对额度释放。另用现场模板生成的候选目录复核选项通过。未创建 GPU 工作区。

Policy 和门户 ConfigMap 与 Deployment 已通过 Kubernetes 服务端 dry run。当前未发布。02 缓存待导入，01 终端执行 `bash scripts/operations/r55/stage.sh --stage`。本次离线产物位于 target/r55-control.tUzbQXof，门户来自 target/r55-merged，均按摘要锁定。重新构建需重新核对路径、来源提交和摘要。

导入后中央依次执行，失败立即停止。

```bash
python3 -IBu scripts/operations/r55/release.py --check &&
python3 -IBu scripts/operations/r55/release.py --policy &&
python3 -IBu scripts/operations/r55/release.py --portal &&
python3 -IBu scripts/operations/r55/release.py --verify &&
python3 -IBu scripts/review/r55/browser.py --trial
```

各阶段的滚动更新或内置验收失败时脚本尝试恢复该 Deployment 的原模板。已登记的版本和不可变配置保留，重跑 Policy 时核对同名版本。独立浏览器验收失败时人工核查最新发布记录及 R44 临时工作区。模板切换后需重新核对并更新目录版本。
