# R15N：Agent、官方SSH、网页终端与VS Code真实通过

2026-11-19（新加坡时间）。已读W2/W3/W5 R15N报告，完成CPU网络现场更新和交互验收；CPU新建恢复，保留一个普通成员工作区供用户验收。GPU继续关闭。

## 实际结果

| 检查 | 实际证据 |
| --- | --- |
| 官方模板导入/更新 | 原模板68050cc3…57fd，新版本cpu-r15n-1 / e40be3c5-4e4b-4f52-982e-3b98cd16647d，import succeeded |
| Agent | workspace3aaf7f16-e95f-4e45-a454-40a120aa249f，agent69dbc87a…5bc6 connected、lifecycle ready |
| 官方Coder SSH | 使用合法成员OIDC会话，TLS校验开启，exit0；UID10001、可信workspace ID、读取上轮Home文件及写入新测试文件通过 |
| 网页终端 | 实际浏览器键盘输入并从真实WebSocket回传确认R15N_WEB_TERMINAL_OK、UID_10001、HOME_READ_OK；非页面文字假匹配 |
| VS Code Web | 通过官方owner-only路径应用打开；.monaco-workbench存在，截图显示个人Home和测试文件夹，Code-server health healthy |
| 数据保留 | subjects/budgets/homes/platform_admins保持；14PV14PVC UID/spec/Bound保持；Home配置及100GiB限额未改 |

验收入口：`https://coder-candidate.lab.internal/@r8-member/cpu-agent-r15n`。普通成员r8-member登录后可打开终端和VS Code Web；Lab管理员不是Coder owner，不能把管理员越权读取成员Home当验收方式。

当前保留资源为**2CPU/4GiB/1个活跃workspace**，reserved为0，CPU池开放；管理员namespace无工作负载，GPU两池仍关。沿用原模板自动停止策略，若以后自动停止，可按正常流程再启动；没有将自动停止设置改成永久运行。

## 更新方式与边界

- W3 eb561a9→e215a07、W5 egress QA c18e8c6→624e1cc；目标Go网络/归属回归通过。W5模板13项和独立网络规则已读，不重跑旧认证矩阵/镜像全SHA。
- 模板hostAliases把候选主机名解析到10.0.0.179，候选CA仍按原挂载合并；真实下载、Agent连接及SSH的TLS验证通过，没有忽略证书。
- 现场Runtime仍为bb8c54c…，Policy仍为7c9bffc…，schema仍1—9，**本轮没有镜像导入或root操作**。为先验证功能，在两个指定owner namespace各新增独立 `lab-agent-gateway-r15n` NetworkPolicy：只选择该owner的受管workspace Pod，目的10.0.0.179/32 TCP443；原default-deny/DNS/Coder/同namespace规则保持。旧Runtime只管理自己的固定策略名，不会覆盖该补充策略，已跨多次扫描核对。
- W3新源码中主NetworkPolicy第4规则及日志收口尚未滚动。下一次更新Runtime并确认主策略含相同精确出口后，统筹再按已保存UID/标签/spec只删除这两条补充策略；不提前删除、不广泛重写namespace网络。
- 源码模板允许设置gateway IP，但Runtime源码当前仍有179常量；如果迁移网关，需同时更新网络策略，不能只改模板变量。

TLS/网关宿主、NFS/配额、账号密码、角色与旧退役部署均未改。新CPU工具镜像2bfaec20…尚未导入计算节点；当前运行的仍是原8b4e536d…缓存VSCode CPU镜像。Jupyter、CUDA/模型工具服务不能随本次连接成功一起宣称上线。

## 浏览器证据的分层

首次浏览器登录/选择器等待出现自动化Runtime.callFunctionOn超时，没有误报产品失败。改用真实HTTPS官方OIDC回调取得会话（两个精确来源、CookieJar、state和TLS照常验证），再在独立浏览器context中使用这一合法会话。

普通工作区页和终端截图确认页面实际正常。最终通过浏览器原生输入事件发命令，捕获WebSocket输出：命令本身把标记拆成两段printf，防止把输入回显当执行成功。VSCode通过真实路径代理打开工作台。无需修改Coder前端、Agent认证、浏览器证书或服务端授权。

本轮持有的成员会话已官方logout并复核401，token文件删除，浏览器临时context关闭；用户自己的登录不受影响。工作区和Agent保留供验收，不依赖该临时成员Cookie继续运行。

## GPU独立审查

W2 d830202三项能力约束、W5最后一卡/回滚/commit/证据释放目标通过，原始日志和QA已读取。新容量边界有**两个实际失败**：

1. total4、一份合法reservation占2卡，Refresh返回available3，应为2。当前代码count(*)数的是reservation行。
2. 合法占用1卡后total降为0，再正常ReleaseReservation会因available+1超过total触发23514，用户ledger也无法归还。

此外源码Refresh在锁类型行前读占用，可能覆盖并发admit/释放；observed_at未持久化，updated_at又在admit更新，不能当库存观测时间。以上两项为源码审查，未冒充已跑并发/过期复现。

实际Runtime Decision仍未返回与admit相同的gpu约束，真实Resources定时接线也未完成；不能仅凭admit.gpu已有字段就宣布型号调度贯通。GPU仍留W2分支，未合入CPU/迁移现场10/11。

新两失败fixture `scripts/review/fixtures/r15n-refresh-boundaries_test.go.txt`；日志 `target/review-r15n-gpu/refresh-boundaries.log`。仅随机合成PG，已DROP。新的[四人并行任务与依赖](../coordination/workers/ROUND15P.md)分别交W1/W2/W3/W5，不新增worker。

## 非敏感交接与现场文件

- `docs/coordination/evidence/R15N/resources-snapshot.sample.json`：已验证公开资源截面，仅供mock/fake-clock，不作实时授权。两计算节点各2T4，聚合allocated GPU0、物理列表完整，每卡allocation仍unknown；GPU利用率0不等于可自由分配。
- `gpu-image-facts.json`：r15k CPU OCI的实际manifest/config身份；实际NVIDIA驱动版本尚待用户的非sudo输出，未猜CUDA版本或下载新层。
- `target/prepare-cpu-r15n/evidence/`：network-preflight/network-applied、template-updated、agent-connected、coder-ssh、web-terminal、code-server-browser、preservation-final、workspace-retained、session-cleaned。
- `target/prepare-cpu-r15n/PLAN.json`：补充策略实际对象与范围，private保存前后基线和必要日志；worker只读明确的脱敏交接，不读private。

本轮没有新外网镜像下载、控制镜像重建/导入、真实GPU分配或Jupyter/CUDA实测。保留现有CPU功能，后续镜像与GPU增量不阻塞用户当前终端/编辑器验收。
