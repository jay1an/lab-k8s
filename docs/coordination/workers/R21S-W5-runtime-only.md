# 原W5：等W3 R21S小提交后，只验两处接线

沿用原验收工作树/分支，不新开worker/worktree。必须先取得原W3的docs/reports/W3-R21S.md及准确提交；用户先发W3、完成后再发你。不代修产品、不sudo/SSH/真实集群写/server dry-run、不读Secret/账号/个人文件、不下载或重打镜像。

统筹已完成真实Longhorn/RWX/写满/在线扩容/NAS备份恢复，此轮不重跑；中央参考报告为`/home/jay1an/coder/development/docs/reports/COORDINATOR-R21R-CAPACITY-RESTORE.md`。

仅复验：

1. 真实Runtime备份reconcile发出的Snapshot请求包含createSnapshot=true；定向测试的假API只有收到真实触发请求才生成Ready，并继续到Backup，不接受无条件预置Ready。保owner/任务租约与成功时间语义。
2. 用W3同一提交的kubectl kustomize deploy/lab-runtime最终产物核对权限：Runtime pods create/patch/delete及Longhorn volumes get/list/watch；volumes无写权限；provisioner无Longhorn CRUD且无新增namespace/quota管理。检查真正被引用的rbac.yaml和所有渲染Role/Binding，不用未引用副本当通过依据。

只跑对应的定向Go回归与渲染检查；不重复旧认证、GPU、门户DTO或存储全矩阵，不要求SHA/冻结树。记录准确ref、命令、失败点或两项通过到docs/reports/W5-R21S.md。通过表示本次源码/部署接线两缺口关闭，真实发布后的ServiceAccount权限和门户Home/备份仍由统筹联合验收，不伪称已上线。
