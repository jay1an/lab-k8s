# 首次集群窗口A0：独立数据库与运行包卷

状态：**A0已执行并验收完成**，见[实际结果](../reports/COORDINATOR-A0.md)，定位
`coordination-a0-foundation-accepted-v1`。用户已批准范围并完成root目录准备，11对象、
3卷绑定/3库初始化与初始备份均已完成；下文保留为操作审阅记录，不重复执行。
实际配置已[回填源码记录](executed/A0/README.md)。worker全部暂停，正式入口仍未接入。

用户此前批准的是R10构建，明确不含集群/真实库/Secret/存储写。本次会首次写入集群及
新候选目录，按用户“root留到联合验收”的约定已取得本次具体范围确认。

## 确认的具体范围

执行主机 `lab-control-01`，沿用现有用户kubeconfig，锁定已核验的集群UID。

| 对象/操作 | 精确范围 |
| --- | --- |
| Namespace，2个 | `lab-candidate-r8`、`lab-coder-official` |
| Retain PV，3个 | `candidate-pg-data`、`candidate-pg-backups`、`lab-candidate-r8-runtime` |
| PVC，3个 | 前两个在lab-candidate-r8；`lab-platform-runtime`在lab-coder-official |
| Secret，1个 | 新`lab-candidate-r8/postgres-auth`；随机新bootstrap凭据，只读本地私有文件 |
| 工作负载/Service，2个 | `lab-candidate-r8/postgres` StatefulSet（1副本）及同名ClusterIP Service |
| 新数据目录 | `/data/lab-candidate-r8/{postgres,postgres-backups,runtime-pack}` |
| 数据库初始化 | 仅新实例的coder_candidate_r8、policy_candidate_r8、keycloak_candidate_r8及3个独立角色 |
| 验证与备份 | PVC Bound、真实PG就绪/owner查询、新库初始私有逻辑备份、对象与旧卷保留证据 |

总计11个Kubernetes对象。PG镜像固定PG18.6原摘要，控制节点已有缓存，但执行前必须由
管理员实际检查下载/解包就绪；检查失败即停，不借用其他版本。该阶段只增加PG Pod，
不会启动工作区或占GPU。没有正式入口变更、业务服务上线、Home/硬配额设置或旧数据修改。

## 已固定的操作包

`/home/jay1an/coder/target-r11/foundation-a0-v2`，0700。10个输入文件有SHA256SUMS；
执行证据之后只追加到evidence/。manifest与Secret分开，密码不打印、不放Git。

| 文件 | 用途 |
| --- | --- |
| `PLAN.json` | 集群/盘UUID、对象/目录白名单及明确排除项 |
| `manifests/a0-namespaces.yaml` | 两候选NS |
| `manifests/a0-storage.yaml` | 三个Retain PV与三个PVC |
| `manifests/a0-postgres.yaml` | 新PG的Service与StatefulSet |
| `private/postgres-auth.yaml` | 新bootstrap Secret |
| `private/initialize-databases.sql` | 三库与三个独立角色初始化，默认不执行 |
| `private/database-credentials.json` | 后续候选服务的私有输入，不是既有用户凭据 |
| `manifests/check-databases.sql` | 只读核对实际库owner |
| `tools/root_prepare.py`、`README.md` | 默认只检查；管理员目录准备与准确后续命令 |

SHA256SUMS文件SHA：`c950b78b142c128ddf47685720f1ee1e0ef4fdef228653b651cc83f4674d0087`。
root_prepare.py SHA：`2e5b29010721c3df4a87b8e6b3af7bfc1e6e23b495f01269d2edcd200e494b0c`。
本次只读检查和临时PG18三库SQL验证均通过，未实际执行管理员模式。
最终PG清单把备份PVC挂到 `/var/backups/lab-candidate`，已在只读PG18 fixture中完成
globals导出、三份custom dump及pg_restore目录校验。后续备份由新Pod用户999写本次备份卷，
不需要读取旧备份或再次提权复制文件。v2是本次固定执行包，v1未执行且保留为草稿。

## 执行顺序（确认后）

1. 重新核对计划和源包SUMS、节点/集群UID、`/data`设备UUID与72GiB以上剩余空间、候选
   对象和路径不存在。任何不符即停，既有对象不自动接管或覆盖。
2. 管理员只准备新目录、复制已验收运行包、校验缓存，不执行集群写。服务器仍要求sudo
   密码时由用户在终端输入，不在对话接收、不改sudoers。唯一目录准备入口：

   ```sh
   sudo python3 /home/jay1an/coder/target-r11/foundation-a0-v2/tools/root_prepare.py --prepare
   ```

   只有`evidence/root-prepared.json`证明成功后，统筹才继续同一确认范围。新数据/备份叶子
   UID/GID999，运行包新副本只读并保留所需执行位；原目录与原包不改。
3. 统筹用普通用户逐项`kubectl create`，从NS、Secret、PV/PVC到Service/StatefulSet。
   采用create拒绝覆盖，每条保存脱敏结果，任一失败停止；不因已有对象而改用force/apply。
   临时移除查询子进程代理，不改全局代理或kubeconfig。
4. 先等待3个PVC Bound、PG就绪，再通过stdin向新Pod发送私有SQL；检查库/owner并保存
   初始私有逻辑备份。日志与备份0600，不向终端或对话回显密码/SQL。
5. 保存本次对象身份和9个旧PV/PVC仍保留的证据。候选数据库可用不等于完整平台通过。

## 失败与保数据回滚

停止后续步骤，保存已创建对象/目录/数据库状态，不自动重放部分完成的SQL。需要暂停
新PG时仅将本次 `lab-candidate-r8/statefulset/postgres` 缩至0，先保存状态。
保留全部新旧Namespace/PV/PVC/目录/库/角色/Secret/备份/运行包，不删除任何数据或共享
镜像，不重启旧平台。若管理员目录准备失败，保留仅本次新目录供检查，不扫前缀清理。

本窗口之后才安排身份/服务、正式CA/DNS/Caddy同源入口、真实两用户与Home、精确准入，
再做CPU/单T4和终端/IDE。那些写操作不包含在本次A0确认中。
