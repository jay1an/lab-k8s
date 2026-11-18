# 原W1：实际CLI/导出输出与resize任务字段三个适配缝隙

前55+55检查保留，Scope/RootData/Quota逻辑不重写。当前真实NamespaceReady两者true，内核quota accounting/enforcement true，三个服务active。安装器路径与目录模式由统筹修好，无需worker改安装器/权限。

现场实际剩余问题（新增中央QA `services/lab-storage/tests/test_coordinator_transport.py`，请同步保留功能断言）：

1. **`Kubectl.create` 未请求JSON**：`json.loads(self._run(['create','-f','-']))` 实际stdout是 `persistentvolume/... created`，创建PV后就JSONDecodeError，未继续PVC。必须显式`-o json`或等价输出参数；协议测试用真实子进程fake CLI，没JSON参数只输出人类文本，不能只Mock create返回dict。无效响应要明确失败，不假成功。
2. **exportfs -v省略正向subtree_check**：现有导出片段及真实 `/var/lib/nfs/etab` 均明确有subtree_check，但安装的exportfs格式化输出为：

```text
/data/lab-storage-platform/users/<uuid32>/home
        10.0.0.213/32(sync,wdelay,hide,sec=sys,rw,secure,root_squash,no_all_squash)
```

即开启subtree_check时-v不打印该正向词，关闭才有`no_subtree_check`。当前validator因此误报options differ，实际权限已正确。请按该格式语义规范化，明确`no_subtree_check`仍拒绝，其他必要rw/sync/root_squash/sec=sys不放宽。不是无条件忽略选项。真实非root诊断通过把公开etab复制到私有目录、仅替换本机exportfs副本的状态目录完成，不修改系统NFS；fixture见中央 `target/prepare-home-r14k/evidence/exportfs-format-copy.txt`。
3. **resize在runner入口丢字段**：validate_task返回dict未带operation/previous_quota_bytes，handle再读task.get('operation')永远不会进resize。新增测试从真实raw queue字段走handle、记录executor body，当前得到provision。补齐解析→执行及必要report传递，缺operation默认provision，非法resize参数拒绝；保留租约/attempt/outbox机制，不改W2契约。

统筹已按已核实PV/owner/Retain/100Gi容量补齐缺PVC（正常Kube部署操作，不改SQL/ready），目前PV/PVC均Bound；Root重试走正常管理员OIDC/CSRF接口，新任务只因-v格式校验失败，未造READY。数据/UID/项目ID保留。修订后只需更新Python执行器，无需重新构建Runtime镜像。

只做上述adapter修订和目标+既有相关测试，不root、不读live Secret/真实队列、不集群写。报告 `docs/reports/W1-R14L.md` 与独立提交；不新增worker/旧认证矩阵/整包SHA。
