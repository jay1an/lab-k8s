# R50 · Longhorn 个人实验文件试点

中央产品基线 faa96e1d。先用两个合成账号做可执行、默认关闭的隔离候选。用户无需调整 NAS，禁止直接用 /nas 子目录提供个人交换空间。旧 R49 NFS 生成器仅用于回归，不能作为新方案发布凭据。本轮不动线上，产品实现、隔离验收和正式接入分开记录。

## 统一接口

同目录 fixtures.json 为合成样例，所有 ID 都是测试值。W2 唯一维护授权状态。identity 的六字段绑定保持不变。W2 通过可信控制面显式导入，验证操作者、所属用户、绑定唯一性、单调代次和当前权限，不接受学生自报。generation 是该绑定的授权代次，只有严格布尔 true 才可启用。恢复权限独立显式指定。账户、组成员和人工授权任一失效即拒绝。Nextcloud UID 只在服务端使用。

- W2→W3 在每位用户的 desired projection 和对应 decision constraints 增加可选 JSON 字段 exchange，结构按样例。未配置时省略，保留旧协议；拒绝未知阶段、字段类型错误、越权或绑定不一致。仅 ready 可挂载，pending 仅预留额度，revoked 立即禁止挂载并保留已有卷。撤权不得删除卷或误删 home。资源回收另行审批。W2 和 W3 都要用同一份 JSON 测试序列化和反序列化。不能把 exchange 加到公共库、home 或可自由指定的卷列表。
- namespace 固定 coder-u-<coder_uuid>，claim 固定 exchange-<storage_id>，storage_id 为 32 位小写十六进制。UID/GID 同本人个人盘，挂载名 exchange，工作区路径 /exchange。每人一个 RWX PVC，10 GiB 即 10737418240 字节，类 lab-exchange-longhorn，双副本、Retain。W1 生成待绑定资源与绑定后观察记录。pending 的 pvc_uid、volume_handle 为空，ready 时须核对实际 PVC UID、PV claimRef UID、CSI driver.longhorn.io 和 volumeHandle；不得只查名字。generation 存在控制面和工作负载，不因升代重建 PVC。复用现有工作区 owner 映射方式，拒绝学生选择他人卷。
- W4 服务与卷同 namespace，名称 exchange-dav-<storage_id>，独立单副本，卷在服务内挂 /data。Pod 标签 app=lab-exchange-dav 和 lab.example/storage-id=<storage_id>。HTTPS 端口 8443，Service 同端口。Cloud 由 lab-cloud 的 cloud-0 访问，需要验证实际 Pod 标签。每人预留额外 1 Pod，CPU requests/limits 50m/250m，内存 64Mi/256Mi，临时存储 64Mi/128Mi。W3 负责配额与限制工作区，W4 负责 DAV 及双向 NetworkPolicy 候选。仅受控运维发布器可建 DAV，禁止普通工作区伪造。撤权时拒绝新访问，旧会话和挂载须有处置与核验，无法核验标记阻断。
- W4 对接 R49 服务端计划，入口「我的实验文件」，根固定为 /<storage_id>，沿用 R49 host 的 /<nc_uid> 前缀，DAV URL 为 https://exchange-dav-<storage_id>.<namespace>.svc:8443/<nc_uid>/<storage_id>/。凭据按人和代次隔离，不进日志、用户工作区或模板。旧 home 日备不覆盖本卷，由 W1 独立处理。

## 联调顺序

四人可立即并行，用样例建立各自夹具，不改公共契约。先测 A/B 同名路径与默认拒绝。统筹收齐后按 W2 pending → W3 配额 → W1 卷核验 → W2 ready → W3 工作区及 W4 网盘 → W1 备份恢复 → W2 撤权 → W3/W4 拒绝旧授权的顺序联调。先确认无交换区的老用户无变更。若需变更接口，报告具体字段与兼容方案，不单方面改约定。

上线前另做真实双节点调度、跨节点一致性、卷满、备份回读、网络隔离、凭据轮换、工作区关闭后仍可访问、真实 Nextcloud 刷新与撤权验收。只有合成试点通过后才考虑 r22a、r22b。关闭时停写、卸载入口并保留卷。禁止复用历史 NFS UID 99 证据宣称通过。
