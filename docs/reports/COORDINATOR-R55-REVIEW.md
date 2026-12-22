# R55 合流与发布准备

W2 修复与报告已合入 d09be295、6de085d9。中央 PG16 隔离回归 13 项通过，覆盖原先返回 400 的 CPU 登记、双 CPU 与 T4 发布、学生读取和未审核镜像拒绝。门户生产构建通过。连接刷新用例首次失败，全套复跑 195 通过、17 跳过，相关文件另跑三次均通过。

合流版 Chromium 预演使用候选静态资源和浏览器内目录，接入真实 Coder。两个 CPU 选项均在官方创建表单正确选中。R44 实建 VS Code，确认参数、镜像、Agent 连接，已删除并核对额度释放。另用现场模板生成的候选目录复核选项通过。未创建 GPU 工作区。

Policy 和门户 ConfigMap 与 Deployment 已通过 Kubernetes 服务端 dry run。预检时尚未发布。02 缓存导入步骤，01 终端执行 `bash scripts/operations/r55/stage.sh --stage`。本次离线产物位于 target/r55-control.tUzbQXof，门户来自 target/r55-merged，均按摘要锁定。重新构建需重新核对路径、来源提交和摘要。

本次导入后中央依次执行，失败立即停止。

```bash
python3 -IBu scripts/operations/r55/release.py --check &&
python3 -IBu scripts/operations/r55/release.py --policy &&
python3 -IBu scripts/operations/r55/release.py --portal &&
python3 -IBu scripts/operations/r55/release.py --verify &&
python3 -IBu scripts/review/r55/browser.py --trial
```

各阶段的滚动更新或内置验收失败时脚本尝试恢复该 Deployment 的原模板。已登记的版本和不可变配置保留，重跑 Policy 时核对同名版本。独立浏览器验收失败时人工核查最新发布记录及 R44 临时工作区。模板切换后需重新核对并更新目录版本。

## 2026-12-22 正式发布

02 已确认 Policy 镜像 10bc5df1，目录 workspace-images-7002ba266469，门户 portal-r55-378054f3f298。两项 Deployment 均 1/1，线上资源摘要通过。管理员发布三项环境成功，R44、r22a、r22b 的目录与当前模板逐项一致，匿名访问 401。

Chromium 正式页面无替换。两项 CPU 选择均在 Coder 正确预选。R44 创建 VS Code 工作区，核验 1 核、2 GiB、无 GPU、实际镜像摘要与 Agent 连接。已停止、删除、核对额度释放。另跑 browser.py --gpu，T4 可选 PyTorch，账号授权或额度不足时创建禁用。本次未验证有权限账号的 GPU 实建。未更改存量工作区。
