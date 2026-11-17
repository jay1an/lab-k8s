# 原 W3：小修发布判据，交可执行 Runtime/Home/CPU 试点包

沿用原树/分支，合入 `coordination-round14-start-v1`，先读 `contracts/R14-HOME-QUOTA.md` 与 `docs/reports/COORDINATOR-R13H.md`。R13H的明确免费/许可分支、参数和CA已合流；不再重复旧模板修订，不新worker。

一、小修仍在的真实缺口：

- publisher对500仍用子串 `"rbac: forbidden" in detail or "template metadata" in detail`。中央注入 `execute transaction: update template metadata: database connection unavailable` 仍exit0。恢复**精确detail等值**，before/after GET必须200且目标ID正确，不能两个错误都转{}相等就算未变化。
- 显式mode必须在真实底层publisher入口也生效，不能只有shell wrapper要求、直接publish_template.py --apply却默认free-gate。许可不支持的acl在任何写前blocked，不自动切换模式。
- 保留正确PATCH/user_perms/group_perms/读回以及免费组织可见说明。免费实际Pod权限由受控模板、Policy白名单/预算/Grant和Runtime准入保证；不要宣称已做付费独享ACL。

二、进入实际部署准备，而非再交只能echo的总清单：

- Runtime controller与admission均仅覆盖两试点UUID，基础设施/旧用户不碰。若当前只有webhook selector受限、controller仍处理所有desired-state用户，补真正owner筛选与测试。
- W2新增quota.home_storage_bytes，按共同契约将唯一lab-runtime-budget的PVC数量/requests.storage动态投影，允许Home初建及resize维护，不能保留固定100Gi手工字段或零PVC；NamespaceReady独立于HomeReady，并由真实controller向Policy上报。W2的claim依赖它，不能用SQL标ready。
- 交两个可直接生成/执行、默认计划的本地包入口：A Runtime基础/必要权限网络/Namespace状态+W1 Home接线；B 同一TLS来源的有限准入+公开CA ConfigMap+实际template/version登记+CPU创建/停止/重建/权限负例。包读取真实输入文件/Secret引用/镜像引用，统筹注入；缺少值明确逐项列出，不编值、不省掉执行逻辑。
- 消费当前候选实际域名、8099/8100、Coder3000、已缓存镜像、runtime-pack路径；不再重新要求导入工作区镜像或重建A0/A1。Runtime镜像若因新源码需重建只给本轮context/命令，构建导入由统筹处理。测试用合成digest必须标清不是真发布值。
- Home使用control-01:/data/lab-storage-platform，前端预算决定容量。保留Retain与同UID身份；quota调整维护由W1执行，Runtime正确处理PROVISIONING/重绑期间，不提前允许计算。

三、用独立合成Policy/Kube/官方Coder协议做目标集成：NamespaceReady使真实任务可以领取、Home pending不循环阻塞PVC、存储配额变化、两个owner范围、免费未批owner/版本拒绝、计算stop观察后释放。模块fixture只能证明接线；真正NFS/配额/Pod/终端IDE留联合窗口，报告别写通过。

交 `docs/reports/W3-R14.md`。可定点改Runtime及自己的部署目录/publisher，W2生产DTO由W2改、W1存储由W1改；不root/真实集群API写/读live私密，不整包SHA或重做完整身份矩阵。
