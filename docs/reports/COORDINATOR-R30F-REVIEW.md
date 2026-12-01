# R30F：原问题已修复；W2/W4合流，仅W1发送入口待收口

2026-12-01，新加坡时间。读取 W1 282148c、W2 1928338/b06dcac、W4 765b4f6/515a809。

## 本轮通过

- W1 上轮 4 项独立 probe 全部通过：真实 CR 结构、缺 used 不 fresh、真实 0、请求基本字段。
- W2 隔离随机 PostgreSQL：missing/null 拒绝、错误项目请求不部分写位置、原 NFS 正例均通过，
  无 skip；测试库和 PG 进程已清理。
- W4 原 3 文件 7 项、正式 quota 嵌套结构的 2 项均通过；采样来源/原时间/过期状态已正确读取。
- W2/W4 产品及报告已合入中央，合流点 2a79dd8；只是源码合流，未执行 migration 0026 或部署。

## 实际 producer → API 联调仍失败

中央调用 W1 observe_once.build 生成请求，送入 W2 真实 HTTP handler + 随机 PG。
只将样本时钟对齐测试环境，不替换字段或数值。5 个场景：

| 场景 | 结果 |
| --- | --- |
| NFS 有效 quota=0 + 位置 | 200，通过 |
| Longhorn 位置上报 | 400，附带 usage.used_bytes=null |
| NFS quota 失败，但位置有效 | 400，同样被无效 usage 阻断 |
| 合法 location-only 接收正例 | 200，通过 |
| PV名与Longhorn volumeHandle不同 | 409，上报拿handle覆盖了已登记Home卷名 |

说明 W2 的 location-only 能力正确；应由 W1 adapter 只发送有效观测部分，不能放宽后端缺值校验。
Longhorn 当前不提供新文件用量，不能强塞一个空 quota 观测。全部未知时不发送成功样本。

## W1 sender / kubectl adapter

- 两个自建回环 HTTP 服务之间注入 302。W1 send 跟随到第二个 origin，并带上测试 Authorization；
  已复现 second_origin_requests=1、credential_received=true。仅合成凭据，无真实 Secret 或外部请求。
  Origin 字符串不是目标校验；应拒绝重定向并避开继承的系统代理。
- 实际 KubectlClient.get('Node',...) 生成 get Node，指向 core Node；Longhorn磁盘路径回退需要
  nodes.longhorn.io，不能因模拟 client 返回正确对象就当实际 CLI 已接通。

## 复现与后续

```bash
python3 scripts/review/r30f-producer-probes.py \
  --source /home/jay1an/coder/worktrees/w1-platform-storage --out target/review-r30f
python3 scripts/review/r30-run-policy.py \
  --source /home/jay1an/coder/worktrees/w2-round6-auth-evidence \
  --producer-fixtures target/review-r30f/producer-cases.json
```

证据 target/review-r30f/{producer-cases,sender-result,node-resource-result}.json、
policy-producer-chain.log。原独立 probe 判据保持，新增真实入口/API/发送边界检查。

只原 W1 按 R30G-W1-producer-delivery.md 修，W2/W4 本轮关闭，不重派；W3/W5无任务。
不新 worker/自动消息，现网仍 R29；无镜像构建/导入、真实库迁移/采样上报、磁盘迁移/扩容或工作区启停。
保留用户并行修改的 .gitignore、CONTRIBUTING.md、README.md、.gitleaksignore 及未跟踪 W5 报告。
