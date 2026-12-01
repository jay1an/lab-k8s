# 仅原 W2 R30K：给门户实际使用的 /me.home 补上同一观测

沿用原树/分支。读中央docs/reports/COORDINATOR-R30J-BACKEND-LIVE.md。
R30功能与后台已现场上线，迁移0026已完成；你的R30F缺值/原子修复已通过，不返工它们。
这是统筹漏验的一个调用方补接，不是重做R30或修改采集算法。

## 实际原因

前端LiveApi.getMe()→GET /api/v2/lab/platform/me，PortalProvider直接将session.home
交给StoragePage/OverviewPage。两页不调用getMyHome()。
handleMe当前out.Home=homeView(*home)，没有disk_usage/storage_location/quota usage观测。
而handleMyHome和admin目标详情已正确。真实r8-admin在/me是used=null/location无，在/me/home
是4096字节+fresh+控制节点位置。只给/me/home修接口不会修好页面。

## 最小改动

仅Policy的handleMe组装Home时，复用handleMyHome现有的
homeDiskUsage/attachStorageLocation/attachHomeUsage（或同等共享只读组装），按登录owner+当前卷
附加disk_usage、storage_location、quota.used_bytes/usage_*。保留各自原采样时间与fresh/stale/
unavailable语义；不伪造0，不用Home.updated_at或请求时间续期。

若沿用本人Agent读取，保持现有5秒总预算和持久缓存回退，不新增远程调用策略/高权token；
管理员列表/详情仍用目标缓存，不扩成N次Agent调用。保留/me的subject、csrf_token、usage、
pools、grants及权限检查，不改认证/配额/注册/磁盘字段写入或数据库迁移。
不需改PortalProvider/页面、模板/Runtime/helper/采集器/units，不触真实库/账号/Secret/用户文件。

## 验证

中央新增scripts/review/r30-summary-home_test.go，通过overlay运行：

```bash
python3 /home/jay1an/coder/development/scripts/review/r30-run-policy.py \
  --source <你的树> --summary-boundary
```

自有随机PG：无workspace的NFS观测fresh/stale下/me.home与/me/home的quota、位置、disk_usage
一致，原时间不变；会话字段保留。补有样本/无样本/Longhorn旧路径的必要目标验证，
保原缺值拒绝和原子写入。不能仅测HomeCard或拿富fixture直接喂组件就说调用链已通过。

交一个小源码提交和docs/reports/W2-R30K.md，顺带Git提交；不自动推main/部署/开新worker，
不重建镜像或跑历史全矩阵。中央验收后只准备一个Policy镜像更新，其他worker无新任务。
