# W3 R50 第十八轮 · 按调度后的真实 DAV Pod 复核额度释放

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `ea3bf658` |
| 源码提交 | `a42c89b3` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R50-EXCHANGE-18.md` |

只改本树 `services/lab-runtime/internal/controller` 及本报告。没有修改中央、其他工作树、
模板、Policy、备份、真实集群、账号、数据库、NAS 或凭据，也没有发布。

## 修复

- 在 DAV 受控管理链校验中区分**控制器模板**与**调度后的真实 Pod**：
  - Deployment/ReplicaSet 的 `spec.template.spec` 仍禁止预先填写 `nodeName`；
  - 真实 Pod 允许调度器写入的 `nodeName`，仍要求 `nodeSelector.lab.example/role=compute`；
  - 真实 Pod 仍必须通过受控镜像、固定 args、100m/128Mi/64Mi requests 与
    250m/256Mi/128Mi limits、security context、exchange/auth/tls 卷、挂载路径、
    `subPath=files`、只读、代次、storage-id 和真实 ownerReferences UID 链校验。
- Pod 以及 controller 模板现在拒绝额外 `initContainers`/`ephemeralContainers`；异常容器、
  错误父链、缺失 UID/代次、错误镜像、revoked binding 和孤儿 Pod 继续计入
  unattributed，不能获得释放。
- 保留第十七轮 Home/可选 SSD/Exchange/公共卷的精确准入和 DAV 管理链排除逻辑。
- 测试夹具 `davChainFixture` 现在对 Deployment、ReplicaSet、Pod 做独立深拷贝，避免三个
  对象共用同一个 spec map；函数名、`davAPI`、`r50ExchangeState`、`trustedDAVObjects`
  签名保持不变，中央 `dav18.go.txt` 可直接加载。
- 新增自有测试覆盖：
  - 调度后的真实 Pod（含 `nodeName`）可识别，never-created 经完整扫描阈值只释放一次；
  - 同一真实 Pod 在正常 workspace 停机后，DAV 常驻三对象不阻塞 workspace 回收；
  - Deployment 模板预填 nodeName 仍阻断；
  - 额外 initContainer/ephemeralContainer 仍阻断；
  - 孤儿 Pod、错误 owner UID、错误镜像、缺失代次、revoked binding、未配置 DAV 镜像等
    前轮负例继续阻断。

## 验证

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint/services/lab-runtime
export PATH=/home/jay1an/coder/tools/go/bin:$PATH GOTOOLCHAIN=local GOPROXY=off
bash /home/jay1an/coder/development/scripts/review/r50/dav18.sh "$PWD"
bash /home/jay1an/coder/development/scripts/review/r50/home-exchange17.sh "$PWD"
go test ./...
```

结果：

```text
dav18.sh                              PASS
  TestCentralDAV18 scheduled/template-node/extra-init/orphan
  TestCentralLiveDAV18                  SKIP (coordinator-only, R50_LIVE_SAMPLE unset)
home-exchange17.sh                     PASS
  ready/ssd-enabled/pending/revoked/missing/wrong-generation/foreign
go test ./... -count=1                 PASS
git diff --check ea3bf658 HEAD         PASS
```

## 未覆盖与残余限制

- 未连接真实集群，未运行 `dav18_live.py`；`TestCentralLiveDAV18` 按设计在本轮离线
  执行中跳过，需由统筹用现场实际 Deployment/ReplicaSet/Pod 样本执行只读回放。
- 真实集群的调度 nodeName、默认 Pod 字段和现场 ownerReferences UID 值仍以现场回放
  为准；本轮仅在内存合成样本中验证。
- 额外 initContainer 负例为合成测试，未在真实集群给 DAV 添加容器。
- 未修改准入、模板、Policy、W4、备份或部署开关；`go test ./...` 为本地模拟测试，
  不等于正式单账号或集群验收通过。
- 真实调度后的 DAV Pod 是否能被当前现场镜像/模板全部字段识别，仍需现场回放 3/3
  后确认。

## 回退

撤销 `a42c89b3` 及本报告提交即可回到 `ea3bf658`。没有删除或修改任何现有 PVC、Longhorn
卷、Home、数据库、备份或发布配置；若已存在真实 DAV/workspace，应先按授权流程停止/清退
并保留数据，不能通过删除卷或绕过准入回退。
