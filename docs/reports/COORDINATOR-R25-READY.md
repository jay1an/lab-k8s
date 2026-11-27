# R25：W5验收通过，两个服务的更新包已准备

2026-11-27。已读取 `docs/reports/W5-R25.md`，报告验收ref21ba61c，中央c43df49仅新增文档，
对应产品目录一致。W5报告保持未跟踪原文件，不代其修改或加入Git。

## 接收范围

W5定向Policy、独立Store/HTTP关闭重建、坏metadata/共享盘、前端资格/用量和四项样式对比
检查均通过，失败0/skip0。前轮统筹独立故障回退/隔离/主题验证已通过，本轮不重复整套。
同进程重建不是OS进程重启，fixture图片不是生产浏览器，真实首份用量仍未采集。
所有worker本轮关闭，无新任务或自动消息。

## 实际发布包

目录 `/home/jay1an/coder/development/target/prepare-portal-r25`（0700）：

- Policy：173.8 MiB，Portal：21.5 MiB；均linux/amd64，运行UID分别65532/101。
- 来源c43df49，与W5已验产品无差异。Go二进制及Portal正式构建通过，后者production、
  fixture=false、dirty=false、source_verified=true。
- 全部使用缓存、pull=never，无新增下载。OCI归档/镜像引用和平台/运行用户只做必要检查，
  不新增整包SHA审计。镜像已真实导出，不是占位摘要。
- 根导入脚本默认只读预检通过；两个目标实际 Kubernetes server dry-run 通过。
  基线20份PVC UID/spec；当前没有运行中的用户Pod，未启停任何工作区。
- 只更新 lab-policy/lab-policy 和 lab-portal-candidate/lab-portal-candidate 镜像；
  Runtime、Coder中文资产、网关、TLS、个人盘/文件、用户预算和旧兼容路由保持。

控制节点用户终端一次导入：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-portal-r25/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-portal-r25 --execute
```

预计 `imported=true/count=2/services_updated=false`，这一步不发布服务。
密码只在终端输入。由于修改节点镜像缓存需sudo，统筹不使用其它方式绕过。

## 导入后统筹执行

`deploy/coder-candidate/home-pilot-r22/operator/portal_release_r25.py publish`。
它先获取当前Policy库一致性custom dump（0600/私有目录）并用匹配PG工具核目录，再允许
新Policy启动自动应用新增表迁移0025；不是删除/重建旧库。备份失败则不开始服务更新。
备份原 helper 的凭据仅在内存、stdin及容器临时pgpass，不进参数/日志；调用有超时。
保留旧镜像和表兼容性，不自动执行任何删表式回退。

随后两个deployment rollout、PVC和用户Pod基线、正常成员HTTPS、用量与公开新资产复核。
还未收到a2首次采集启动的明确选择，不因普通“验收结束/OK”而启动或更新真实工作区。
用量功能上线后仍需新模板首采集；无记录继续显示未知，不造0。

证据：包内`checks/{qa-accepted.json,policy-build.log,portal-build.log}`、`images.json`、`PLAN.json`。
本报告时未root导入、未备份/迁移真实库、未部署新服务。`.kube/`和W5旧文件均保留。
