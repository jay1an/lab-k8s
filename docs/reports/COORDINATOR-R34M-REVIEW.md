# R34M：两份收尾工具暂未验收，只原W1/W2定点修订

2026-12-02（新加坡）。已读原W1 a4b5344、原W2 d26ec7a/ae9417b及报告；未合入其产品、未执行真实退役。已上线的管理员Longhorn100GiB/真实NAS备份结果保持。

原worker测试独立复跑：W1 4/4、W2 6/6通过。它们主要覆盖plan/输入和源码字符串，未覆盖下列实际执行路径。

中央 `python3 scripts/review/r34m-retirement-probes.py`，11个新增反例均复现缺口；只有自有临时文件、mock root判断（Linux实际仍普通用户）、假HTTP及两个回环端口，未root/生产网络请求/真实账号/集群/文件写。

## W1

1. 真正observe_execute：Longhorn registry无管理员条目时KeyError；NFS路径经plan自动发现后execute仍load(args.registry_nfs=None)，TypeError；已有条目时仅重启NFS observer，Longhorn LoadCredential快照不会刷新。现网此管理员是新迁入Longhorn，必须走新增条目路径。
2. retire_plan拒绝实际无横线UUID源目录；却放行包含带横线ADMIN子串、经`..`指向受保护r22目录的路径。当前retire --execute只是返回executed=false，并无删除动作；不能将计划放行误报成已经发生跨用户删除，也不能把占位动作当可执行交付。
3. archive_execute接受任意source/target，自有不在允许范围的目录被实际复制；未验证control/data UUID/NAS挂载。未在真实NAS执行，也未触碰其他文件。
4. 代码审查：归档无前后来源稳定性检查，部分失败后目标非空导致重试受阻；报告所谓mode/owner完整保留与实现不符，应明确内容+源元数据归档、NAS允许99:99，不引入UID0 chown要求。

## W2

1. 真实初态running+COMMITTED+旧controller：execute先Policy suspend，然后因旧snapshot blockers退出，官方stop从未被调用。前置条件应分阶段，先停、再新鲜观测释放、最后删除。
2. 实际main/LiveClients控制流在许可假HTTP中写complete=true，但没有任何Coder suspend或Coder delete-user调用；只删除workspace/Keycloak。不得把IdP删除当撤销Coder会话，原R6已证明两者独立。
3. workspace删除后IdP首次失败，重跑仍再次stop已删除workspace，失败退出，无法续接；普通Coder roles=[member]也被当管理员拒绝。
4. 实际urllib跨不同回环端口的302跳转把Authorization传至另一个origin。仅为合成凭据/本地接收，不是现网泄漏；必须精确来源和拒绝API跳转，而不是只检查源码没有verify=False。
5. 代码审查：Policy PATCH使用Authorization Bearer，现有serve.go public明确取Coder-Session-Token/Cookie；Cookie写还需CSRF，应复用正常管理员Browser，且与Coder owner维护会话区分。
6. 执行未重新读取真实workload/ledger/身份，信任静态snapshot。删除workspace使用未经本轮验证的DELETE调用；改用项目v2.38.7实验中已实跑的POST builds transition=delete并轮询job。Keycloak还缺注销/停用阶段。checkpoint不应只记录文字就代表实际阶段完成。

## 下一步

只发原W1 R34P、原W2 R34P，两份可以同时开始，各改自己的工具。W1最终host retire仍后置于统筹真实账号/集群清退；W5 R34N暂缓，等两者修完且统筹给合流ref再短验。不新开worker，不做旧GPU/身份/存储大矩阵，不实际退役。
QA产物target/review-r34m/{W1-original.log,W2-original.log,probes.json}；此轮只本地提交，不push。
