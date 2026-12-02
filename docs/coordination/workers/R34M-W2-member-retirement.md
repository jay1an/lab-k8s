# 原 W2 R34M：旧测试成员退役工具，仅准备与隔离测试

沿用原W2，不新worker/分支，不root/真实集群写/真实账号或Secret读取。中央验收基线ea84507，读当前STATUS、COORDINATOR-R34L-LIVE，必要源码git show读取，不合中央整树、不重跑R6认证矩阵。

r8-admin已迁Longhorn100GiB且NAS备份通过，保留UUID913005cc-de2e-4ecc-a987-8dd770bcaf98和Lab管理员角色；r22a/r22b保持。**只退役r8-member**：Coder UUID ef9e04e7-5ecd-4248-8d0f-00eaf4a11286，UID/GID10001。用户已明确批准删除这个旧测试成员与试验。

实际只读发现：官方Coder该账号active，仅一个workspace cpu-agent-r15n，ID3aaf7f16-e95f-4e45-a454-40a120aa249f，Coder显示running；其namespace coder-u-成员UUID内无Pod，旧Deployment coder-3aaf… replicas1，Policy一个COMMITTED预留f5dc9cbf-62f8-4012-8922-cfadc99098e0。不能直接删DB行或先删PVC。

在deploy/candidate-artifacts/legacy-nas-r34/下交受限operator工具：默认计划/检查；--execute只供统筹。复用existing trial_support.maintenance/common helpers（Coder owner维护会话，与r8-admin Lab管理员不同，不给管理员升级Coder owner）。模板和正常账号/权限逻辑不改，不增加新的平台删除API。

流程必须逐阶段留简短状态，可安全重试：

1. 精确核Coder UUID/用户名/非管理员、真实owner/workspace集合，意外多对象则停。官方Coder suspend撤会话，Policy正常管理员PATCH把旧成员置suspended并审计；不触碰其他账号。
2. 通过官方Coder停止→删除上述workspace，轮询job确实完成；核实际Pod/控制器消费者消失和Policy正常观测预留RELEASED。超时/失败就保留盘和状态，不能直接SQL退账。若旧控制器残留，仅交给统筹经过authoritative owner/binding+精确UID验证的清理计划，别把用户labels当授权或做前缀批删。
3. 无workspace/活跃预留后，官方Coder删除旧账号；Keycloak仅lab-candidate realm内精确对应的旧用户logout/停用/删除，核UUID/username/email/已有映射，不把Coder UUID当Keycloak UUID，不删realm/client。Policy审计/历史行可保留suspended墓碑，明确这是保留审计不是仍有可登录账号，不raw SQL清库。
4. 输出给W1/统筹的retirement状态/剩余阻塞，不执行NFS/PV/路径/兼容地址清理。Ready只能由实际API与观测形成；默认准备态不伪造true。

真实接线资料仅Secret引用：Keycloak在lab-idp-candidate/keycloak，Service keycloak HTTP8080；bootstrap管理员Secret lab-idp-admin keys username/password。内部origin执行时从该Service精确解析并校验，不触碰旧lab-portal/keycloak；公开域名不开放admin路径。realm=lab-candidate，IdP账户ID应实际查验并与已知Coder身份绑定，不猜。
Coder公开HTTPS必须显式信任docs/coordination/executed/A1/candidate-ca.crt，禁止关TLS验证。现有common.Client默认HTTPS不含该CA，勿直接照搬导致失败；不把凭据发往跳转目标。密码/Token只经受保护引用、进程环境或stdin，不进argv/报告/Git；临时维护服务始终logout并wait。

隔离测试只覆盖本工具的新顺序/对象不匹配拒绝/重复执行/失败不删账号不退账/TLS与来源约束，不跑旧大矩阵、无下载。W1/W2可并行；W1最终host退役与W5联合短验依赖本提交及统筹真实清退结果。

交docs/reports/W2-R34M.md、具体ref与命令/结果，本地提交不push。worker不实际执行退役，不自动联系其他会话。
