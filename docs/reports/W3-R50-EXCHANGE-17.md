# W3 R50 第十七轮 · 正式工作区准入与 DAV 常驻对象额度回收

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `4e63c098` |
| 源码提交 | `16c9b77a` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R50-EXCHANGE-17.md` |

只改本树 `services/lab-runtime/` 及本报告。没有修改中央、其他工作树、模板、Policy、
备份、真实集群、账号、数据库或 NAS；没有发布。

## 修复

### 1. Home、可选 SSD、Exchange 和公共卷的精确准入

- 删除 `home.go` 和 `ssd.go` 对普通 claim 的重复 allowlist 检查；精确卷集合统一由
  `StaticViolations` 的 `VolumeClaims + PublicVolumeClaims + HomeClaim + SSD.Claim +
  Exchange.Claim` 检查，继续保留 Home/SSD/Exchange 各自的 UID、GID、代次、路径、
  subPath、标签、只读、撤权、镜像、资源等专项规则。
- 没有增加前缀放行，没有把 exchange 当作普通 PVC，没有放宽 `datasets/models` 只读限制。
- 新增完整 `StaticViolations` 与 Handler（经后端 verdict）Deployment、ReplicaSet、Pod
  测试，覆盖真实 Home、可选 SSD、`datasets`/`models` 只读卷以及无授权、外人卷、
  冒用、过期代次、错误 subPath、pending、revoked、旧模板等拒绝场景。

### 2. Controller 对受控 DAV 管理链的排除

- Controller 增加 `ExchangeDAVImage`（由现有 `cfg.exchangeDAVImage` 传入）；未配置镜像时
  不排除任何 DAV，旧行为保持不变。
- 只在完整扫描能严格证明同一条受控链时，才把该 Deployment、ReplicaSet、Pod 从
  unattributed 计数中排除：
  - 当前用户绑定必须是 `ready`，namespace/owner UUID、storage-id、claim、generation
    与 DAV 对象完全匹配；
  - Deployment 名称 `exchange-dav-<storage_id>`、Deployment/RS/Pod labels、
    generation、镜像、固定 args、resources、security context、exchange/auth/tls
    卷和挂载路径/subPath/只读限制全部复核；
  - 真实 `metadata.ownerReferences` UID 链必须是 Deployment UID → ReplicaSet UID →
    Pod UID（controller=true，apiVersion/kind/name/uid 精确匹配）。
- 任何伪造、缺失 UID、错误 owner、错误镜像、缺失代次、revoked 绑定、孤儿 Pod 或未知
  对象继续计入 unattributed，保守阻断 never-created / 回收。撤权停写、DAV mount 清退和
  正常 workspace 行为没有被绕过；没有删除任何对象。

## 验证

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint/services/lab-runtime
export PATH=/home/jay1an/coder/tools/go/bin:$PATH GOTOOLCHAIN=local GOPROXY=off
bash /home/jay1an/coder/development/scripts/review/r50/home-exchange17.sh "$PWD"
go test ./...
```

结果：

```text
home-exchange17.sh                      PASS
  TestCentralHomeExchange17 ready/ssd-enabled/pending/revoked/missing/wrong-generation/foreign
go test ./... -count=1                   PASS
```

另运行了中央既有 `pilot.sh` 和 `combine.sh`：均 PASS。新增 controller 测试验证：

- 常驻有效 DAV Deployment+ReplicaSet+Pod 时，失败/未创建 workspace 经完整扫描阈值只
  释放一次；
- 三对象中的 Pod 成孤儿、RS owner UID 错误、Deployment 镜像错误、Pod 缺失代次、
  revoked 绑定均继续阻断；
- 未配置受信 DAV 镜像时不排除对象，保持原行为；
- 无 DAV 时现有 controller/never-created/正常回收测试不变。

## 残余限制

- 本轮是本地模拟（fake Kube/Policy、合成对象及 Go overlay），没有操作真实集群，也没有
  正式联调或发布。`home-exchange17.sh` 的中央用例仅覆盖准入；真实 Coder 工作区启动、
  DAV 实际常驻、Controller leader 历史和现场回收仍需统筹现场验收。
- Controller 的 DAV 模板校验与 admission 的既有可信模板规则保持同一字段契约，但在
  `internal/controller` 内实现（admission 测试导入 controller，直接复用未导出函数会形成
  测试导入环）；两边均覆盖镜像、参数、资源、安全上下文、卷/挂载/只读/subPath、代次
  和 ownerReferences UID 链。
- DAV 仅在当前 binding 为 `ready` 时排除；`revoked` 或非受控对象会继续保守阻断，需要
  DAV 清退流程完成后再释放。
- 未修改 W4 的 DAV 清单、W2 Policy、模板或备份；中央合入后的真实最小资源、真实
  ownerReferences 默认字段和现场 API 形态仍由统筹复验。

## 回退

撤销 `16c9b77a` 及本报告提交即可回到 `4e63c098`。没有修改或删除现有 PVC、Longhorn
卷、Home、数据库、备份或发布配置；回退不会自动删除任何对象。若现场已有受控 DAV 或
workspace，先停止/清退并按运维流程保留数据，不能用删除卷或绕过准入作为回退。
