# R23 用户验收：工作区规格、个人磁盘及申请语义

本轮基线中央 `574837d`。只做兼容的可选字段扩展，保留现有字段、鉴权、配额/审批与 `/me/home` 内部路由，不迁移/重建磁盘。

## 已核实事实

- r22a 总预算2vCPU/4Gi/2workspace，两工作区各1vCPU/2Gi，目前均运行且已占满。CPU池本来直接可用；POST /requests 的409实际 `details.reason=approval_not_required`，不是对象并发变更。2vCPU/8Gi还超过账号总内存预算。不得自动加额度或把免审批理解为无限资源。
- 最初a1新模板/Agent正常，a2仍旧e40be3c5…、outdated=true、Agent timeout。用户随后回复“请继续工作”，统筹已只更新a2到当前e4438569…并恢复connected，a1构建/Pod和共享盘UID未动，两者留运行供用户使用。worker不得再次停止/重启。
- Home API 已返回 backend.kind/配额enforce=longhorn，quota.used_bytes=null。UI不认识longhorn，且尚无文件系统用量采集。当前metadata只有CPU/内存等，没有个人盘用量。
- Longhorn任务对整个用户PVC对应Volume创建Snapshot/增量块备份到NAS，已是真正整盘数据备份；无需另造rsync。备份不包含容器镜像/内存。latest含真实created_at、source_snapshot_at、completed_at；active=null时前端错误只看active导致空白。

## 可选响应字段（W2生产，W4消费）

GET `/api/v2/lab/platform/workspaces` 各item新增：

```json
{
  "spec": {"cpu_millicores": 1000, "memory_bytes": 2147483648},
  "template_outdated": false,
  "template_version_id": "<official-latest-build-version>"
}
```

spec是当前配置规格，来自官方latest build的parameters或严格匹配该代的可信绑定，不是账号总预算，不是实时使用率。缺证据spec=null；没有outdated证据时null或省略。停止后配置仍可展示，占用释放另外由实际状态/账本说明，禁止把停止配置显示成仍占CPU/RAM。

GET `/me/home` 可选 `disk_usage`：

```json
{
  "status": "fresh",
  "total_bytes": 1021313024,
  "used_bytes": 16777216,
  "available_bytes": 1004535808,
  "observed_at": "<RFC3339>",
  "source": "coder_agent"
}
```

status为fresh/stale/unavailable。没有采集时status=unavailable、数值null；不得0填充。超过120秒为stale并展示上次时间；不能把物理volume.actualSize（含快照/副本）当用户文件用量。配置容量仍取现有quota/CSI；文件系统有效容量可因开销较小。统计仅用于展示，绝不参与授权、初始化READY、硬限额或释放账本决策。

允许以owner+当前volume隔离的有界缓存保留上次值；停止或服务重启后没有记录就unavailable，不为本轮新造持久化采集体系。UI无需新数据即可先正确展示容量和“暂未采集”。

## Agent metadata 小契约（W3生产，W2读取）

key固定 `personal_disk_usage_v1`；result.value为一行JSON：

```json
{"schema_version":1,"owner_id":"<Coder UUID>","workspace_id":"<UUID>","volume_name":"<trusted home volume>","total_bytes":1021313024,"used_bytes":16777216,"available_bytes":1004535808}
```

用固定Python3/statvfs对模板可信个人盘挂载路径采集，interval60s、timeout3s；used=(blocks-bfree)*frsize，available=bavail*frsize。owner/workspace/volume来自官方datasource和gate，不能用用户填入路径；不递归du、不读文件、不加root/exec权限、不装采集daemon。采集时间用官方metadata的result.collected_at；校验数值有限/非负/范围和owner/workspace/当前HomeVolume匹配，再选本人共享盘最新有效记录。缺key/旧版本/离线/坏JSON/其它用户/PVC不匹配均不可当新数据；保Home端点和其他功能可用。

W2使用现有只读三scopes，不换ALL/owner，不为指标增加节点代理或pods/exec权限。旧无metadata模板仍能启动，只显示“暂未采集”。

## 前端语义

- 用户只见一个“个人磁盘”：容量、已用/可用及真实用量条、状态、最新采集/备份时间。Home只解释挂载位置，不再列两套Home/虚拟盘；普通用户隐藏重复“设定/实际上限”和配额实现术语。管理员可保留必要配置。
- 备份叫“个人磁盘备份到NAS”，Longhorn显示快照模式；展示 active ?? latest 的真实时间。created_at叫提交时间，不能冒充开始时间；source_snapshot_at才是快照时刻。状态中文；去掉固定live_file_copy说明。仅手动与自动开关须一致，不宣称未验收的自动周期已成功。
- CPU直接可用时不把用户送进开通审批POST；显示总量、占用、剩余，提供安全工作区入口。超总额度提示联系管理员提额，停止其它工作区只能释放占用，不能提升总额度。未知409仍正常报错，仅准确识别approval_not_required；保留重复请求幂等逻辑。

W2/W3/W4可同时开始，W2先交DTO小提交；W4依本契约写兼容视图后消费真实DTO，W3交新模板源码/导入包后统筹发布采集。全部无现场写、无新worker、无额外SHA/旧全矩阵。
