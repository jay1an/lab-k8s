# 原 W1：只补最终发布封装，不重做业务功能

继续原 `/home/jay1an/coder/worktrees/w1-platform-storage` 与原分支。先读中央
`/home/jay1an/coder/development/docs/reports/COORDINATOR-R9.md`。
审查定位 `coordination-round9-pack-review-v1`；**产品冻结仍是coordination-round8-code-accepted-v1
（61ebbe46b60e6b4eb915403dc85d5af5382cbe85）**，不要把新QA/协调文档变化误当产品重开发。

你交的包已实际找到：
`/home/jay1an/coder/target-r9/release-4bc09d3-20261116T130510`。
90个文件hash、4个amd64 binary、runtime-pack校验、3个provider真正离线安装、production
Portal/退出JSON都通过。**复用这些已验证文件，不重复编Go/前端，不重跑R6/R7/R8。**
镜像未构建如实null是正确的；缺builder不能解释为什么没有Dockerfile、挂载补丁或README。

只完成下面四项，在源码checkout之外新建一个0700、不可覆盖的R9F目录，保留旧包不改：

1. **存储自包含。** 当前发布lab-storagectl --help都因缺scripts/storage/storage.py退出1。
   带齐冻结版本共享storage脚本、执行器及运行依赖，使用包内相对结构或包内wrapper设置
   LAB_STORAGE_REPO。不要指回/home/.../development或worker工作树。给manifest storage组件
   `entrypoint`（包内相对路径），它在无继承LAB_STORAGE_REPO、包外cwd下--help能exit0。
   不修改已验收storage业务实现，不执行真实quota/NFS命令。quota-helper若无编译器，
   查可验证旧制品或交可执行编译上下文/依赖/准确最后命令，保持blocked，不伪装已编译。
2. **完整服务镜像上下文。** 为lab-policy、lab-runtime、lab-resources、lab-portal交实际
   context目录、Dockerfile与明确build/import/核验命令。binary COPY源必须真的在context
   中；非root/只读根/端口/工作路径与已过清单一致。Portal使用已验证HTML和审查过nginx
   配置，不重编/绕开source_verified/hash检查。可以在deploy/platform/release/新增封装实现，
   不改Go/React/权限或W4源目录。无用户态builder仍不build/push/import，镜像摘要保留null。
3. **公开身份JSON真正交接。** 给包内实际ConfigMap和Deployment挂载patch，使用已验证
   portal-identity-config.json。ConfigMap在lab-portal-candidate，data键identity-config.json；
   对Deployment lab-portal-candidate/container portal以subPath=identity-config.json、
   readOnly=true挂到/usr/share/nginx/html/identity-config.json，别盖住整个HTML目录。
   外层release记录这两个文件和公开JSON的hash，保留原HTML元数据。组件文件与最终合流
   来源明确，不只再放一个JSON声称“已接”。
4. **真实可重建入口及联合手册。** 把完整打包程序提交到deploy/platform/release/，包内
   也保留可追溯副本，支持明确的source/input/output；新目录拒绝覆盖，所有输出hash最终
   校验。README/操作脚本实际存在，写准确命令和文件名，不用“按各Dockerfile”指代不存在
   的文件。分清私有bootstrap→OIDC-only/精确RO token、镜像构建→导入、PG/Namespace→
   Secret→工作负载、A/C复用同TLS、UUID/registry/Home/零额度→CPU→一张T4。未知真实输入
   明确阻断，给来源/取得步骤，不伪造READY/Secret/UUID。镜像Keycloak26.8.2来源/manifest
   摘要可只读查询核验，无需root；无网络/工具就交准确待执行命令并说明已证据的边界。

## manifest接口（相对本次包根；都指真实文件）

- sourceRef/frozenCodeRef/sourceTree/frozenTree如实写实际commit/tree。新增封装/文档允许
  全树不同；产品目录tree须与冻结ref一致，记录productTrees以便审查，不能自报假相等。
- components中lab-policy/lab-runtime/lab-resources各补 `buildContext`、`dockerfile`、
  `buildCommand`；Portal同名字段放manifest.portal。binary SHA与imageDigest始终分开。
- storage组件补 `entrypoint`（可执行脚本或Python入口）。
- portal.identityDelivery = {"configMapManifest":"deploy/portal-identity.yaml",
  "deploymentPatch":"deploy/portal-identity.patch.yaml"}；可选其它包内文件名但内容要匹配。
- 顶层 `operatorSteps` 指README/完整联合手册，`packager`指包内打包程序副本。
- 所有payload入SHA256SUMS。日志/源码/配置不能偷偷新增在校验外，不自我循环hash校验文件。

只有封装目录与文档可新增；服务/前端/contract/storage/既有部署模板目录保持冻结tree。
当前默认W2来源路径已通过，仍不用其可选--source-root；打包wrapper自己读sourceRoot与该
选项不是一回事。原W2/W3/W4不重派，有必须改产品的具体问题交统筹判断，不顺手改。

## 你的验收

把中央 `scripts/review/r9-release-probes.py` 原样复制到你现有worktree对应路径，不改判据，
运行：

```sh
python3 scripts/review/r9-release-probes.py --release /本次新R9F包的绝对路径
```

当前证据中央target/review-round9/release-10d5f1e8/review.json，8过4失败。它比较冻结产品
目录、实际文件/元数据，跑真正离线provider安装及storage --help，检查context、公开JSON
与单文件只读挂载。不要将此状态说成业务代码又不通过或总要求更多root；这些封装可本机做。
为新上下文/脚本做相应语法/COPY输入检查；真实OCI执行无条件就明确未执行。

交W1-R9F.md、实现提交、**具体发布目录**（不用通配符）、实际文件/校验结果和准确最后
管理员步骤。产品代码验收不重开，不新worker/分支，不自动发其它会话消息。
无root/sudo、管理socket、系统服务/集群写/server dry-run、真实库/账号/NFS/硬配额/
mount/chown、镜像build于管理daemon/push/import、DNS/正式TLS/网关变更授权。
原4320已于21:26:39 SGT按TTL结束，不恢复旧演示/4190、不另起网页候选；旧数据/备份保留。
