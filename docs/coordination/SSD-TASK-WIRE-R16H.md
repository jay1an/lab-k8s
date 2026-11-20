# R16H SSD交接定稿：一套任务协议、两阶段Ready

统筹决定，2026-11-19。用于原W1/W2/W3后续实现，解决已经复现的字段分歧；不代表部署批准或现场能力已验证。本文的**字段名与职责作为统一实现目标**，W2写入正式类型/契约/真实HTTP，W1/W3直接据此编码，不再等对方重新设计名称。若发现具体技术冲突，交小提交说明并完成其它项，不能停在报告“第一版”。

## 2026-11-20补充：类型与证据必须严格，不能走旧捷径

R16J 原生复验补充（实现目标，不是新一套协议）：Runtime 绑定请求的实际包络是 `{owner_id,revision,ready,evidence:{space_id,pv,claim,pv_uid,pvc_uid,claim_ref_name,claim_ref_namespace,claim_ref_uid,server,share,capacity_bytes,bound}}`，证据位于 `evidence` 内；share 对应本人 `ssd_spaces.storage_path`，不是所有用户共用后端路径。W1 实际 `backup_generation` 是 `gen-…` 字符串，应原样贯穿类型、数据库和结果，不能换成整数或另行编造。同步须保存原生产者完成结果，新增列不等于已写入。具体 [R16J 验收](../reports/COORDINATOR-R16J-REVIEW.md)、[R16K 收尾顺序](workers/ROUND16K-POLICY-CLOSURE.md)。

以下补充来自R16H实际消费者，覆盖旧报告中的兼容放行/字符串建议：

1. **backend_evidence是类型化JSON对象**，不对对象json.dumps成字符串，也不接受魔法字符串“verified”代替完整证据。字段统一为W1已经输出的backend_id/node/mountpoint/storage_root/filesystem_uuid/uid/gid/project_id/quota_bytes/inode_limit，以及`project_readback{projectID,inherit}`、`owner_readback{uid,gid}`、`quota_readback{blocks,softBlocks,inodes,softInodes}`、`export_state`；不再要求旧directory_project/export两个字符串。W2核对实际读回与登记/目标：project归属与继承、实际owner、字节/KB单位和inode限制及export_state=READY。[双方共同样例](evidence/R16J/backend-report.example.json)是唯一交接形状，样例为合成，不用于部署。
2. report与renew都必填owner_id/revision/attempt/lease_id/worker_id并校验；task_id与URL一致。新SSD尚未上线，**不保留缺owner/evidence就直接空间READY的兼容分支**；将新SSD旧测试更新为真实两阶段流程，保留已发布Home/CPU/鉴权接口兼容。
3. node/backend仅放物理源、容量/承诺与能力；UID/GID属于owner统一身份，project属于filesystem+owner独立登记，源目录为本人路径。不能让同后端所有人共UID/project/nfs_path，也不能为每人复制整盘容量。扩容条件UPDATE必须检查受影响行数，未承诺容量则整事务拒绝/回滚。
4. 后端报告成功只置backend_ready和PROVISIONING；绑定证据确认后才空间READY。状态观测/同步成功不得增加配置revision。sync不要求effective_bytes、不改变空间额度，必须保存备份代次/一致性模式/完成结果，成功才更新时间。
5. binding-status按W3现有`SSDBindingEvidence`传输space_id/pv/claim/pv_uid/pvc_uid/claim_ref_name/claim_ref_namespace/claim_ref_uid/server/share/capacity_bytes/bound；namespace从claim_ref_namespace和owner规则核对。W3已负责读取实际Kube对象验证driver/Retain/RWX等，W2严格核对当前传来的字段、登记与配置代次，不能忽略evidence只信ready。若增加字段须同小提交更新双方，不能要求生产者未发的另名字段。**W3先get核对既有对象归属/来源/绑定，再create-or-verify；外来对象在任何force-apply之前拒绝**，不修改、删除或接管。
6. W1循环实际续租且带owner，失租停止/不发布，验证固定backend/profile匹配。生产NAS profile要验证目标挂载/远端提交，NAS掉挂不能自动mkdir成一份本地“成功备份”；本机临时目录替身明确合成。W2领取任务按受控node/backend分派，不能让A领取B任务后以profile mismatch把B任务置失败。
7. DesiredState、admit/helper、Decide constraints和Runtime使用同源owner/UID/claim/状态/容量；Decide.ssd至少包含owner_id和ready或status=READY，不能只输出claim而让身份/就绪检查失去输入。断言真实JSON经最终准入仍可用，不只模板fixture。

只使用 [两compute的/data SSD](SSD-COMPUTE-FACTS-R16.md)，系统盘排除。旧Home仍由已有流程管理；新SSD独立容量、文件、PV/PVC和备份，默认不开，普通成员不能传路径/UID/节点身份。下例均为合成，不可直接seed现网。

## 1. 统一任务与执行器映射

| API字段/值 | W1实际消费 | 规则 |
| --- | --- | --- |
| owner_id | executor user_id | 不再读取不存在的coder_user_id |
| operation=provision | register/provision | 创建空间或核验同一目标重放 |
| operation=resize | resize | 对已登记空间改额度；不通过新分身份实现 |
| operation=sync | backup | 实际复制并发布备份 |
| status=READY/FAILED | completed/failed内部结果的映射 | 传给API前统一成READY/FAILED，不直接发送小写completed |
| desired_bytes | quota_mib转换 | W2先向上规范成整MiB并按同一值计预算/展示/下发；W1不向下截断或自行增加承诺 |
| revision | 配置代次 | 只因管理员改变配置增加；成功同步/采样不增加此值，内部registry版本不得覆盖它 |

内部路径固定：`POST /internal/v1/storage/ssd/tasks/claim`、`POST /internal/v1/storage/ssd/tasks/{task_id}/report`。只internal listener/storage角色；不把服务token交浏览器。领取返回`{"task":null}`表示无可执行任务，不能下发缺输入任务让runner KeyError。

任务必须包含：

```json
{
  "task": {
    "task_id": "11111111-1111-4111-8111-111111111111",
    "space_id": "22222222-2222-4222-8222-222222222222",
    "owner_id": "33333333-3333-4333-8333-333333333333",
    "operation": "provision",
    "status": "LEASED",
    "desired_bytes": 33554432,
    "revision": 1,
    "attempt": 1,
    "lease_id": "44444444-4444-4444-8444-444444444444",
    "worker_id": "synthetic-node-a",
    "lease_until": "2026-11-19T12:05:00Z",
    "execution": {
      "backend_id": "synthetic-ssd-a",
      "node": "synthetic-node-a",
      "mountpoint": "/data",
      "storage_root": "/data/lab-ssd",
      "filesystem_uuid": "55555555-5555-4555-8555-555555555555",
      "uid": 10001,
      "gid": 10001,
      "project_id": 100001,
      "inode_limit": 1000,
      "backup_profile_id": "synthetic-nas"
    }
  }
}
```

execution来自W2受保护backend/统一POSIX/SSD登记与W1受保护能力回报，不来自公开PATCH。W2负责配置和登记入口；UID/GID复用已有统一身份，SSD project按文件系统独立登记，不能把Home容量套入。backend_id/node/mountpoint/storage_root/UUID必须和W1本机固定profile相符，路径不符即拒绝，不用HTTP字段任意选择系统路径。备份目标及凭据由本机受保护backup_profile_id解析，浏览器和公开DTO不暴露。

每节点W2明确登记总可承诺预算、安全预留和能力；当前statvfs可用只是观测，不能直接当承诺。初始没有真实能力/身份时保持不可用/待配置，不给无限空间或不完整task。并发分配/扩容在事务里锁节点预算，同一用户多个workspace共用一次个人空间承诺，stop/delete不退这个承诺。

## 2. 执行回报、续租与幂等

回报必带task_id、owner_id、revision、attempt、lease_id、worker_id、status；API校验URL task_id、所属空间/节点/owner及当前配置代次/租约一致，拒绝旧代次/过期回报。已成功同任务的合法重放返回同结果，不重复复制、改额或增加配置代次；篡改结果不能借幂等覆盖。

- provision/resize READY：带`effective_bytes`、`used_bytes`及受控`backend_evidence`，核验挂载UUID、统一UID/GID、目录project继承、实际字节/inode硬限制、NFS导出与源路径读回。W1调用真实适配器产生；本机fake必须明确标合成。只传一个正数不能把空间变成Ready。
- sync READY：带`backup_generation`、`consistency_mode`（live_file_copy或snapshot）、`source_snapshot_at`（无快照null）、`completed_at`、files/bytes。只确认已成功发布的代次，才更新last_success_at；不要求伪造effective_bytes，也不修改空间容量/身份。失败保留SSD可用和最近成功备份/时间。
- FAILED：脱敏error_code/message，可重试；任务失败与数据盘故障区分。无NAS配置/不可达如实不可同步，不伪造成功。
- 增加`POST /internal/v1/storage/ssd/tasks/{task_id}/renew`：同身份/代次/lease延长有效期。W1长操作持续续租；失租时停止并拒绝发布过期结果，不让5分钟过期后两个执行器同时确认成功。
- W1循环不能把缺输入/不支持操作静默当完成；明确回报或拒绝任务，并能在重启后按不可变task及配置代次恢复。内部访问不继承公网代理，NAS备份限速独立于外网5MB/s。

## 3. Ready的顺序，避免相互等待

**W1负责compute目录/配额/NFS/备份；W2负责业务状态/预算/任务/调度/字段生产者；W3负责新SSD卷对象与Runtime投影。** Home旧职责不迁移。compute不因此需要额外Kubernetes写凭据，W3控制器的最小候选RBAC随代码审阅，worker不部署。

1. 管理员配置容量，W2承诺节点预算、登记不可变空间/身份，status=PENDING。公开目标不等于生效。
2. W1完成后端provision/resize回报，W2记录`backend_ready=true`与实际结果，空间先PROVISIONING。一次后端task READY不直接声称可挂载空间READY。
3. DesiredState中的user.ssd给W3足够信息：`space_id,owner_id,status,backend_ready,namespace,claim,pv,nfs_server,nfs_path,uid,gid,desired_bytes,capacity_bytes,revision`。claim和PV命名为`ssd-<space_uuid32>`，namespace按已有owner规则；NFS路径严格来自受控storage_root/users/<owner_uuid32>，不接受用户输入。
4. W3在后端证据齐备后创建/核验该owner的Retain NFS CSI PV/PVC（RWX），跨节点挂载；不加来源节点affinity，不因第二个workspace再创建一份盘。Namespace ResourceQuota需要**Home＋SSD容量合计、至少两份对应PVC额度**；原Home100GiB目标不改。保留owner/claim/PV/实例UID核验，不接管外来卷。
5. W3实际观察Bound与容量/owner/PV/claim/实例UID，向`POST /internal/v1/runtime/ssd/spaces/{space_id}/binding-status`回报（runtime角色）。W2验证配置代次和登记，一并确认backend_ready/binding_ready后才空间READY。W3不能等空间READY才创建PVC，W2不能只等W1报Ready就跳过卷绑定。失败保留数据并给重试状态。
6. W2的Decide constraints输出同源`ssd`与受控volume_claims；admit与真正lab-policy-helper输出字符串`ssd_claim`、`ssd_ready`（以及需要的可信字段）；`ssd_ready`必须反映整个空间READY。无SSD保持旧CPU兼容；启用SSD而未Ready时拒绝，不回退空目录。

Runtime SSD投影须从真实controller→desired/render路径消费，不能只有解码结构体。声明PVC不代替硬配额，目录硬限额不代替PVC Bound。扩容保持目标/实际区别；不支持的PVC缩容明确拒绝保留原文件/实际上限，不伪造已缩容。

## 4. 自动同步与公开页面

W2把定时循环实际挂main，按持久settings/允许频率创建同一sync操作；关闭只停未来调度，手动/定时重叠幂等为一个活动任务。成功/失败/重启不抹最近成功。sync-settings实际返回当前任务或null（请求/完成时间明确），初始NOT_CONFIGURED和公开类型一致；内部lease/路径凭据不导出。

W4当前页面修复已关闭，完整后端小ref出现后再联调保存→开通→状态刷新→同步/失败重试。W5先等真实W1/W2基本开通与手动同步可回报的小ref，再验整链；不反复做只含展示/假suffix HTTP的矩阵。

本轮只代码/合成进程/自有随机PG与临时目录/fake内核，实际/data EDQUOT/NFS/跨节点/直RPC隔离/NAS恢复在后续用户联合窗口。安全预留/实际每人SSD额度未现场批准，不从本文样例自动部署。
