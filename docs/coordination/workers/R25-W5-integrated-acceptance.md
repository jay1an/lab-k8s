# 原 W5：R25 合流后的定向验收

只使用原 W5，不新增 worker/分支。被验收的完整中央 ref **21ba61c**，仓库
`/home/jay1an/coder/development`，分支 `integration/review-round6-closeout`。
先核对应 ref，使用原有安全方式读源码；不要reset/覆盖中央或他人未提交文件。
后续统筹文档提交不改变本次产品；不用让W2/W4先合成另一份源码。

## 已知上下文

官方Coder2.38.7 + 中文Portal + Policy + Runtime + Longhorn RWX个人盘，NAS备份。
R24G仍在线，本批尚未构建/部署。两个r22a真实工作区最近已stopped、旧模板、没有首份新指标；
本轮不连真实账号，不替统筹启停、注入样本或伪造READY。

已合：W2持久观测8ad1723/19f40b0，中央3771376/6a9d8ff；W4配色/说明904f744/bbb3c3c，
中央2b0e950/f634c3e。迁移`services/lab-policy/migrations/0025_disk_obs.sql`新增
home_disk_observations，按owner+VolumeName隔离，保留最后合法文件系统观测。

统筹已独立复测：四种故障回退、Store单调/隔离、HTTP写入/新handler读回、节点资格提示
和主题4项全过；旧相关UI12项已过。不重跑NAS/旧平台/整仓全矩阵，不做SHA审计。

## 本轮只验这些

1. 真实隔离PG + 正常HTTP处理链：有效metadata→数据库行→停用上游/服务重建后仍返回
   原用量/原采集时间；至少关闭并重新打开Store和HTTP服务。没有真的重启进程就明确写明，
   不将换handler冒充进程重启。不读写生产库。
2. 列表错误、格式错误、采集超时、缺少读取器仍返回同卷最后值；从无记录为null。
   旧值超过120秒为stale，不能伪装fresh。检查请求超时/取消保持有界。
3. 新旧样本乱序不回退、跨用户/换卷不复用、共享盘不相加、错误数字/身份不入库；
   Home quota授权不由观测改变，Longhorn后端物理占用不能充当文件系统已用。
4. 个人盘fresh显示值/条/时间，stale保留值且说明非实时，unavailable不显示残值/假0。
   停止保留工作区、删除工作区保留个人盘；没有新增假操作按钮或危险删盘入口。
5. 浏览器候选或实际computed styles核资源汇总、节点CPU/内存/GPU、连接卡可读性；
   计算节点false仍明确不可接收、unknown仍未知，控制节点同义提示不重复。
   可复用已存在的fixture/Edge；不下载大套浏览器。不能用静态样式测试冒充浏览器截图。

已有准确入口：

```bash
python3 scripts/review/r25-regressions/run-policy.py --source /home/jay1an/coder/development
python3 scripts/review/r25-regressions/run-portal.py --source /home/jay1an/coder/development
/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin/node \
  scripts/review/r25-resource-theme-check.cjs /home/jay1an/coder/development
```

第一个自动创建/回收专用用户态回环PG及随机库，无sudo/生产库；第二个复制临时源码，
不修改产品。你可复用runner补少量独立用例，不能改判据让失败变绿。
原截图：`/home/jay1an/coder/target/review-round25/`，全部是带演示标识的fixture候选。

输出 `docs/reports/W5-R25.md`：验收ref、实跑/通过/失败/skip、最短复现和责任文件、
截图真实路径及未验证边界。跳过/fixture不写成真实生产成功；失败及时给最小问题。
禁止root/真实账号/集群/Secret/个人文件/部署/工作区启停，不改额度，不动`.kube/`及未提交
W5历史文件。通过后由统筹准备Policy/Portal更新与真实首采集，不再向W1/W3派活。
