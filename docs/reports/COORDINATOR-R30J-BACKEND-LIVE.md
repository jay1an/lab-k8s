# R30 后台已上线并连续采样；门户摘要仍需补一路观测读取

2026-12-01，新加坡时间。用户host-installed标记真实存在，冻结来源一致，count=2、
observer_installed=true、kernel_quota_checked=true；最初HTTP404是旧API等待，随后发布已完成。

## 已实际完成

- 先核验私有Policy备份，再仅滚动Policy d13658a9/Portal 2da2f206；新Policy已应用0026。
- 两个observer unit均active/running、Result=success，按60秒采样。实际接口两个周期中，
  三个owner的位置时间均推进60秒，r8-admin内核用量采样时间也推进60秒。
- r8-admin无workspace，100GiB旧NFS盘实际used_bytes=4096（4KiB），fresh/project_quota，
  服务端位置lab-control-01 /data/lab-storage-platform/users。
- r22a/r22b仍为Longhorn 1/2GiB，当前副本均lab-t4-01 /data/longhorn。
- `/me/home`与管理员目标详情的同卷观测一致；两普通成员访问admin详情403，匿名/me401。
- 正式HTML引用index-CgsyRZZK.js和index-6niGPuUO.css，实际资产内容与生产包一致；
  metadata=production/fixture=false/dirty=false/a3e2994。
- 发布后check仍通过，20PVC的UID/spec保持，原0运行workspace未被启动。
  NAS/Runtime/Coder/模板/helper/配额/用户目录均未改。

## 未完成的实际页面接线（统筹漏验）

PortalProvider/LiveApi实际读取GET /me，将其home交给StoragePage与OverviewPage；
这两个页面没有调用getMyHome。当前GET /me.home只有homeView摘要，尚未附加R30观测。
同一个r8-admin会话真实对照：

- `/me.home.quota.used_bytes=null`，无storage_location；
- `/me/home.quota.used_bytes=4096`且fresh，含真实位置及原采样时间。

所以后台成功不等于个人磁盘页面已成功；不能告诉用户仅刷新就一定看到结果。
管理员成员详情已经走完整目标接口，能查看新数据。此次只给原W2补handleMe同一Home观测读取，
无需返工后台/前端布局、重装observer或重跑migration。

新增独立Go目标TestCoordinatorR30PortalSummaryUsesObservedHome，在自有随机PG复现失败；
原缺值/原子性/NFS目标仍过。测试库/进程已清理，不改真实数据。

```bash
python3 scripts/review/r30-run-policy.py --source <工作树> --summary-boundary
```

## 下一步

仅原W2按R30K-W2-portal-summary-home.md补GET /me.home，最终只需Policy单镜像更新；
尚未准备这个后续镜像，当前不让用户重复sudo。所有已运行观测保持，其他worker无任务。
相关源码/操作/验收记录做本地Git提交；尚无明确推送选择，不擅自改GitHub main。

证据target/prepare-storage-r30/evidence：observer-{first-cycle,second-cycle,live-verified}.json、
portal-summary-gap.json、production-assets-live.json、backup-verified.json；私有dump/token不提交。
