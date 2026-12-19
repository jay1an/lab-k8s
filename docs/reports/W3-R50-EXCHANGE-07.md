# W3 R50 第七轮 · 绑定后更新与独立 DAV 发布者

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `b098def3` |
| 源码提交 | `256764e5` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R50-EXCHANGE-07.md` |

只改 `services/lab-runtime/`、`deploy/lab-runtime/r50-exchange-pilot/` 及本报告。没有修改
中央脚本、其他工作树、线上 RBAC/webhook 或真实数据。

## 修复内容

1. **PVC/PV 绑定后生命周期**
   - PVC CREATE 仍严格要求 pending、当前 owner/storage-id/generation、启用状态和
     无旧 PVC UID/handle 证据；revoked 阶段不能重建。
   - PVC UPDATE 真实读取 `oldObject` 和 `object`：只有受信 PV binder/GC 可在 pending
     或 ready 阶段更新；要求旧、新对象都为 exchange claim，UID、owner、storage-id、
     generation、容量和除 `volumeName` 外的 spec 不变，`volumeName` 只允许从未绑定
     过渡到正确的 `pvc-*` 绑定值；Ready 的合法 binder 元数据更新可通过。新对象与自身
     比较的旧问题已移除。
   - PVC DELETE 只允许受信控制器，仍需校验旧 exchange 身份；bootstrap/runtime 和
     普通发布身份不能删除 PVC。
   - PV CREATE 仍要求精确 Longhorn CSI 身份，并核对实际 PVC UID 与
     `claimRef.uid`。PV UPDATE 读取旧、新对象，核对旧新身份、claimRef、CSI handle、
     类/Retain/容量并读取实际 PVC；PV DELETE 只允许受信控制器/Longhorn CSI 身份。
     动态 PV 名和真实 handle 按 `pvc-<PVC UID>` 生命周期核对。
   - 普通 home/public 卷不匹配 exchange 条件时保持旧路径；不扩大删除权限。

2. **独立 DAV 发布身份**
   - 原 `ExchangePublisherNamespace/ServiceAccount` 仅用于初始化
     (`lab-publisher/exchange`)：W1 PVC 和 bootstrap Pod。
   - 新增 `ExchangeDAVPublisherNamespace/ServiceAccount`
     (`lab-publisher/exchange-dav`)，对应环境变量
     `LAB_EXCHANGE_DAV_PUBLISHER_NAMESPACE` /
     `LAB_EXCHANGE_DAV_PUBLISHER_SERVICE_ACCOUNT`；`main.go` 增加对应 flags。
   - DAV Deployment 只能由独立 DAV 发布身份创建；DAV 的 ReplicaSet/Pod 仅可由可信
     控制器链处理。bootstrap 身份不能创建 DAV，DAV 身份不能创建 bootstrap Pod 或
     PVC，runtime 不能作为常规发布者绕过身份隔离。缺失、与 bootstrap 同账号或未知
     身份均不能取得 DAV 发布权限。
   - 保留合法的 controller owner chain、调度绑定和未配置镜像直接拒绝行为。

3. **RBAC 与前置条件**
   - bootstrap Role 移除 PVC delete，Pod delete 仅按渲染的 resourceNames
     `exchange-bootstrap-<storage_id>`；无 PV 权限。
   - 新增独立的 `lab-exchange-dav-publisher` Role/RoleBinding 样例，使用
     `lab-publisher/exchange-dav`：只能创建 Deployment（名称/类型由准入限制）并对
     `exchange-dav-<storage_id>` 做 get/update/patch/delete；无 PVC/PV 写入、通用 Pod
     写删、Secret 读取或用户工作区权限。Kubernetes create 不能只依赖 resourceNames，
     因此由准入限定对象类型和精确名称；认证/TLS Secret 由独立密钥流程准备。
   - 说明默认关闭、实际发布前需配置两个不同身份、镜像摘要、实际 Secret 和最小
     RoleBinding；未把它们写成真实凭据。

4. **测试**
   - 保留 `r50PVC()` 测试助手，增加完整 `Handler.Review` 正反例：W1/W4 实际样例、
     缺失/同账号/未知 DAV 身份、bootstrap↔DAV 交叉操作、runtime 绕行、ready 绑定
     控制器更新、UID 改变、revoked 重建、PVC/PV 删除与身份判断。
   - 实际 W1 bootstrap 和 W4 DAV 样例副本继续在 testdata 中重放。

## 验收

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd services/lab-runtime && go test ./... -count=1)
git diff --check b098def3
bash /home/jay1an/coder/development/scripts/review/r50/pilot.sh --lifecycle
```

结果：

```text
go test ./... -count=1                         PASS
git diff --check b098def3                      PASS
pilot.sh --lifecycle                           PASS
  Pending / Ready / UIDMismatch / RevokedRecreate all PASS
```

补充观察：中央当前默认 `pilot.sh`（未切换合成 DAV 身份）仍以
`lab-publisher/exchange` 创建 DAV，因此按新规则在 Deployment 用例返回 403；
`PersistentVolumeClaim`、`Pod`、ControllerChain 和 Unconfigured 仍通过。这是要求的
身份分离结果，不应恢复同账号双用；需统筹将默认 pilot/combine 的 DAV 提交者切为
`lab-publisher/exchange-dav` 后复跑默认套件。

## 未测边界

- 未连接真实集群/Longhorn/CSI，未执行真实 PVC/PV 绑定、真实 RBAC 授权、Webhook
  服务端 dry-run 或生产 Secret 挂载；未运行真实 W1 初始化镜像/W4 DAV/Nextcloud。
- 真实 binder 在生产 API 上的对象形态以中央生命周期脚本和实际 W1/W4 样例为准；
  `claimRef.uid` 与 `pvc-<PVC UID>` 的真实生命周期、动态 PV handle 一致性仍由统筹
  现场复核。
- 当前中央默认 pilot/combine 的 DAV 身份尚未切换，故其默认套件不能代表本轮完整
  验收；本轮已运行 `--lifecycle` 成功。真实发布前还需现场确认两个不同
  ServiceAccount、Secret 预置、准入 webhook 注册和最小 RBAC 绑定。

## 回退

撤销 `256764e5` 及本报告提交即可回到 `b098def3`。未修改任何现有 PVC、Longhorn 卷、
Home、公共库、用户文件或线上配置；若已创建真实交换卷/DAV，先停止新发布与挂载，
保留 PVC/卷和独立密钥，再由统筹按 W1/W2 流程回收。
