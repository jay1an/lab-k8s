# W3 R50 第八轮 · 限定交换区发布者的工作负载范围

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `1391a7fa` |
| 源码提交 | `b50db369` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R50-EXCHANGE-08.md` |

只改 `services/lab-runtime/` 及本报告。没有修改中央脚本、其他工作树、线上配置、真实
集群、凭据或用户数据。

## 修复

- `Handler.Review` 在普通工作区绑定、home-init 和 Policy 调用之前先约束两个交换区发布
  身份：
  - `lab-publisher/exchange`（初始化发布者）只能提交受控的
    `app=lab-exchange-bootstrap` **Pod**，进入 `reviewExchangeBootstrap`；其余普通
    工作区、DAV、home-init 或其他对象类型直接拒绝。
  - `lab-publisher/exchange-dav`（DAV 发布者）只能提交受控的
    `app=lab-exchange-dav` **Deployment**，进入 `reviewExchangeDAV`；其余普通工作区、
    初始化 Pod、DAV Pod 或其他对象类型直接拒绝。
  - 普通 Coder provisioner 继续走原普通工作区 Policy 路径；两个发布身份被拒绝时
    **不调用普通 Policy**。
- 保留指定路径：受控 exchange PVC 创建/受信绑定控制器更新删除、初始化 Pod 清理、
  controller owner chain、scheduler binding，以及无管理命名空间的兼容行为。没有扩大
  发布者权限，也没有依赖 Policy 恰好拒绝。
- 新增 `Handler.Review` 测试：
  - 两个发布身份提交普通 Deployment、普通 Pod、home-init Pod 均拒绝且 Policy 调用数为
    0；
  - 初始化身份提交 DAV Deployment、DAV 身份提交初始化 Pod/非 Deployment DAV Pod 均
    拒绝且不会进入 Policy；
  - 普通 Coder 请求仍获准并正常调用 Policy；
  - 发布身份在无关命名空间仍保持放行且不调用 Policy；
  - 保留前轮 W1/W4 样例、交叉身份、生命周期和负例测试。

## 验收结果

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd services/lab-runtime && go test ./... -count=1)
git diff --check 1391a7fa
bash /home/jay1an/coder/development/scripts/review/r50/pilot.sh
bash /home/jay1an/coder/development/scripts/review/r50/pilot.sh --lifecycle
bash /home/jay1an/coder/development/scripts/review/r50/combine.sh
```

结果：

```text
go test ./... -count=1             PASS
git diff --check 1391a7fa           PASS
pilot.sh                           PASS
  TestR50Pilot 包括两个发布者的合法/交叉/控制器链用例
  TestR50PilotWorkspace 普通 Coder 与两个发布者身份全部通过
pilot.sh --lifecycle               PASS
  Pending/Ready/UIDMismatch/RevokedRecreate PASS
combine.sh                         PASS
  7 个 Python 检查通过；TestR50Combined/NoMount 通过
```

以上中央脚本均读取已提交的各工作树 HEAD；未在真实集群执行。

## 未测与对接边界

- 未执行真实集群的 webhook 注册/服务端 dry-run、真实 RBAC 授权、真实 Coder 生命周期、
  真实 Longhorn/CSI 或真实 W1/W4 运行；本轮为本地假 API + 合成样例/提交树复现。
- 两个发布身份仍需统筹配置不同 ServiceAccount、镜像摘要、Secret 与最小 RBAC；准入
  已保证身份与对象类型不匹配时不会落入普通工作区或 home-init/Policy 路径。
- 普通工作区、home、公共库及现有轮次负例保持原有路径；真实发布前的前置条件由统筹
  现场验收。

## 回退

撤销 `b50db369` 及本报告提交即可回到 `1391a7fa`。未修改任何真实 PVC、Longhorn 卷、
Home、公共库、用户文件或线上配置；若已产生真实交换资源，先停止新发布和挂载，保留
卷/PVC/Secret，再按 W1/W2 受控流程处理。
