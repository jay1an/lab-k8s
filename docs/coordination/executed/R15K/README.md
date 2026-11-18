# R15K现场记录（当前CPU暂停）

模板 `68050cc3-94a0-4f31-95ba-8cefacb957fd` 原活动版本 `d5cd57fe-e980-41a0-90db-9aa8a391668b` 已经官方API导入/切换到 **f9f1d78d-eea4-403c-bd98-9dee5cd34205**，名称cpu-r15k-1，模板源码产品点f8e6bd3，缓存CPU镜像未改变。旧版本保留，不重新创建同名模板或重做身份/Home。

现场主机包/凭据在 `target/prepare-cpu-r15k`（0700），此处仅公开非敏感结果。`tools/update-template.py` 已用于此次唯一切换，包含expected旧版本保护；它不是幂等重复入口，勿再运行。之后修订必须读取实际活动版本再新建关联版本，不覆盖运行中的工作区。

- Runtime仍为已验收的7266cc33…36a5c，Policy仍原R14版本，本轮没有上线未通过联合检查的新控制服务。
- CPU pool关闭，closed_reason为“试点暂停：正在修复系统默认 Pod 容忍项兼容”；GPU未开。
- 新试验workspace4bfeb1f2-27d4-4dc9-a650-e25417c34777，create build960cc30d-db9d-4ad7-9fbb-880962fe0620，真实Deployment/ReplicaSet创建成功，Pod因原生NoExecute容忍项被误拒，没有运行或写入Home。
- 管理维护会话只对上述构建执行官方cancel；对已经核对namespace/owner/workspace标签且记录UID的该次阻塞Deployment做定点删除；正式成员stop/delete均succeeded，GETworkspace410。最终试点Namespace中Deployment/RS/Pod/Service均0。
- 两条RESERVED未清：旧0c89798c…7ab3与本次4bfeb1f2…4777，各2000m/4GiB/1workspace；合计4000m/8GiB/2workspace，used=0。不得SQL清零或假造Pod观察。待W3收口后通过已验收Policy与修订Runtime正常回收。
- 14PV/14PVC UID/spec/Bound、两Home100GiB与budgets整行保留，三存储unit active。无sudo、镜像导入、生产迁移、NFS/网关/TLS更改，临时会话/进程回收。

新W1镜像只在私有本机namespace验证；实际manifest993d1311…84edb6，尚未导入任何节点或纳入活动模板。当前CPU仍使用原8b4e536d…04bab缓存镜像。

下一步依 `docs/coordination/workers/ROUND15K.md`，W3三项修复通过后准备统一更新包；不要重跑旧Home host/resume/update、账号bootstrap、A1入口或大镜像下载。
