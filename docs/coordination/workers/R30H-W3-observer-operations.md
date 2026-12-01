# 原 W3 R30H：只读磁盘观测后台与两服务上线包

这是新的集成收尾任务，沿用原 W3 工作树/分支，不新 worker/自动消息。
**W1/W2/W4 的 R30/R30F/R30G 功能已验收合流，不再返工产品。** 中央冻结产品
`a3e2994ce1bb3bd93322e39332673e72a1ccf299`，仓库 `/home/jay1an/coder/development`。
读 `docs/reports/COORDINATOR-R30G-ACCEPTED.md`、`contracts/r30/HANDOFF-R30F.md`。
你的范围仅部署集成、operator 脚本/units/最小 RBAC 与相关 fixture 检查；不改 W1/W2/W4 业务。

## 已有产物与现场边界

- 中央 `target/prepare-storage-r30/`：SOURCE_REF、两份已用缓存构建的 OCI/images.json、生产
  Portal contexts、`observer-source/` 自包含七文件。只读复用，不覆盖/重建/下载/SHA全审计。
- observer 入口 `services/lab-storage/observe_once.py`，支持 nfs/longhorn、once/interval；
  nfs 的 load_quota 依赖同源 scripts/storage/storage.py，保持包内目录布局，不能依赖开发树。
- 现场 Policy/Portal 仍 R29，Runtime R26、模板 c2e、helper R28。新 API 和迁移0026尚未部署。
- r8-admin 仍控制节点 /data 旧 NFS 项目配额100Gi、project100000、无workspace；A/B已Longhorn。
  NAS现192.168.1.201；控制节点.205，计算节点.210/.211。旧10.0.0.179 NFS兼容路由必须保留。
- 2026-12-01中央只读刷新：20份PVC，**当前0个运行workspace Pod**。别用旧“2运行Pod”断言，
  更不要为验收启动任何workspace。发布计划到执行时必须重新捕获实际基线。
- control→Policy internal Service ClusterIP:8100已可达，旧GET观测路径返回404。具体内部地址
  由中央从Service读入私有inputs，不硬编码；不能假定宿主可解析*.svc域名，也不公开8100。

## 交付

1. **两服务发布脚本**：只更新Policy/Portal。参考已验收的
   `deploy/coder-candidate/home-pilot-r22/operator/portal_release_r25.py`：prepare/check/publish、
   fresh PVC/运行Pod基线、Deployment identity/spec/resourceVersion保护、仅镜像server dry-run。
   新Policy启动会加migration0026，发布前沿用受控私有Policy备份，不导出到Git。
   只含两个精确镜像的导入器可复用storage_import_r29.py；实际导入仍用户终端sudo。
   不更新Runtime/Coder/模板/helper/网关、用户参数、容量或工作区。
2. **持久只读采集接线**：NFS采样需读取内核project quota，使用既有root executor配置中的
   可信helper/device/mount/registry绑定，不能重新配置/修权限/设置quota。Longhorn只读K8s元数据，
   使用专用最小只读身份，不复用管理员kubeconfig/通用exec/nodes-proxy/Secret读权限。
   可用两个专用systemd unit：NFS必要的配额读权限，Longhorn低权限用户/DynamicUser；密钥经
   私有文件/LoadCredential交付。不要为了采样挂载卷、遍历文件、启动Pod或读取其他用户文件。
3. **targets/registry**：由可信Policy Home登记及PV映射渲染，不接用户传namespace/path/project。
   NFS实际root registry可能保留已经迁走的A/B旧绑定，不能直接全部按NFS发送，否则409会使循环
   停在旧账号；应按“当前Home后端+当前卷”过滤。Longhorn用当前登记claim/namespace/PV，不拿旧
   NFS registry套新卷。先支持当前三名试点，用可维护targets输入；若仅覆盖静态试点要明确说明，
   不能宣称自动覆盖未来所有新用户。未知保持旧样本/时间，不送假0或刷新旧位置。
4. **采样周期60秒**：现fresh阈值120秒，不能照入口示例用300秒后又把“总过期”带回页面。
   使用已验收W1 source，不改计量算法。每用户故障不处理其Home/配额；服务可恢复并记录错误。
5. **私有配置/最小RBAC草案**：建议复用已有lab-storage-system命名空间，专用observer SA只读
   PVC/PV、longhorn-system volumes/nodes/replicas；不给写资源/Secret权限。host k8s凭据、Policy
   storage token由中央填入，服务端只用既有storage角色。worker不读取真实Secret/账号/私有配置，
   不apply；生成仅供中央执行的具体资源表/预检。不要照旧草案凭空引用不存在的lab-storage命名空间。
6. **host安装器**：默认inspect/plan，不root、不改服务。--execute才在用户终端sudo执行，安装
   /opt下独立版本的observer代码、/etc下独立私有配置和两个专用unit；保留旧执行器配置/凭据/
   registry/units及个人文件，不切换旧executor版本。重复执行只能维护自己的对象，不递归chown数据。
   尽量将两镜像导入与observer安装收敛为一次用户终端步骤；安装时若API仍R29，后台可准确显示
   waiting_for_api，随后中央发布API后自动开始采样，不能让同步systemctl启动卡住等中央更新。
   可异步启动或由simple服务先等目标路由可用；等待不造成功，不带token跟跳转。
7. **验收/回退说明**：导入成功≠采样成功。最终需新API收到r8-admin真实quota读数（无workspace）
   及A/B真实副本位置，member/admin同卷一致，停止后缓存过期保原时间；记录两个以上周期。
   回退仅停/禁用新observer、恢复两服务镜像；新增观测表保留，不动PV/PVC/文件/额度。

## 本轮 worker 验证与报告

仅用自建fixtures/temp目录测试root安装流程的plan/idempotency/失败保留；不sudo/部署/真实账号/
Secret/个人盘。验证包外cwd、无继承LAB_STORAGE_REPO时observer能导入并--help；内部API不可用
时正确等待而非伪造Ready，安装失败不破坏旧executor；不给私有数据做全量SHA审计。
交小提交及 `docs/reports/W3-R30H.md`，说明默认/执行命令、phase依赖、对象和路径清单、实际未做项。
不要创建“假绿色可部署包”：真实token、目标身份、Helper/CA等缺失明确阻断，由中央真实填入。

W1/W2/W4/W5无本轮新任务。你独立完成后统筹验收集成，再给用户准确的一次终端操作。
