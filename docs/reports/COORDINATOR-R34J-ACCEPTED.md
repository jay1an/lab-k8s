# R34J：迁移代码验收通过

2026-12-02（新加坡）。W2产品635c2c5已合ae663eb，报告/契约合4b4a216；W5原报告/QA原样保存在95fd559。

中央独立运行 `python3 scripts/review/r34j-ready-review.py`：11项通过、0失败，隔离PG目标无skip。
实际验证platform_admins来源、旧标记不授予管理员、三个CLI写动作普通actor拒绝且迁移/Home/任务/审计不变、
管理员begin/switch、正常storage登记10000/10000/r8-admin、实际Runtime controller经Policy HTTP init/final report到READY。
最终100GiB、10000:10000、正确backend/claim/volume及管理员审计；未直接SQL写目标READY。
自有旧NFS源是合成fixture SQL，Kube/CSI是假API观察，明确不证明物理卷或真实数据迁移。临时PG/Policy已退出清理。

W5报告写“角色用例待W2合流”已由此中央实跑闭环，不需要再派一轮；原报告保留不覆盖。
当前只有代码验收完成，R34 Policy/schema27未部署，旧NFS/PV/数据/10.0.0.179兼容都保留。

下一步：准备一个Policy镜像及受限更新计划，真实库备份后更新；随后正常登记身份、begin门控、现场空盘重检和Longhorn canonical切换。
现场写入不由worker执行。GPU节点镜像缓存保持，不重复导入、不新下载。小轮本地提交，不push。

## R34K 更新包已备

`target/prepare-policy-r34k`，产品源3f97d2c，单Policy镜像acb5ce5f8fa87c02f264f88ccd7944f56d51864a220e4adb4b438559e22483ea；190959616字节。
离线复用R31S基础层，未下载。默认导入检查、实际单Deployment image-only server dry-run/prepare/check均过；24PVC、0运行工作区保护。
新受限发布器复用已有稳定镜像更新逻辑，但显式记schema27预期并在发布前调用已用过的backup_policy，保留私密备份及目录验证。
现网只读scope：迁移表无、管理员角色有、预留/任务0、旧Home READY/100GiB/10000:10000/initialized=false。
尚未节点导入/发布/schema更新/迁盘，等待用户终端完成一个Policy镜像导入，不重复两compute的GPU导入。
