# R23G：代码验收通过，两镜像更新包已准备

2026-11-26。W2 `efebc02`/08522cc、W4 `ff893e1`/d8f317e及前置R23/R23F已合中央，
W3采集模板已在此前合入。产品及两镜像来源 `5d7891856fa0`；之后只有统筹发布工具修正。
**代码通过，当前线上服务仍为旧镜像；等待用户终端导入两个新镜像。**

## 实际验收

- 中央定向回归：真实metadata路径/形状/error拒绝、3秒静默超时、正常值及5个数值负例通过；
  页面7项通过（单磁盘标题、最近完成备份时间、manual语义、CPU引导及关闭/未知状态）。
- 在本次新建、仅回环的独立PostgreSQL中实际执行4项R23接口测试，全部通过且无skip：
  Home unavailable/null、正常fresh、当前build规格/stopped配置、旧binding不套新build。
  测后关闭并删除本次数据库目录，未用真实账号库或重跑历史矩阵。
- 合入后相关页面17项通过，包含未知409草稿保留和有效已有请求幂等回放；
  正式Portal类型/构建/现有bundle检查通过，production、fixture=false、dirty=false。
- 源码确认cmd将真正的coderaccess.Client注入Server.Workspaces；handler实际调用当前
  build reader。用量只展示，不改READY、配额、审批与账本。

## 已备产物

目录：`/home/jay1an/coder/development/target/prepare-portal-r23`（0700）。

- `lab-policy` 177.6MiB、`lab-portal` 21.5MiB 两个linux/amd64非root OCI；复用缓存，未下载。
- `images.json` 记录原生OCI引用；`PLAN.json` 限定只替换两Deployment的image。
- 真实server dry-run通过；现场3节点Ready，两个服务各1 Ready；保留全部20PVC的UID/spec
  及2个运行workspace Pod UID。正常独立会话复核r22a两workspace running/connected，
  r22b实例stopped，两人Home READY。没有启停工作区、改预算、动网关或个人文件。
- Nginx配置与退出配置单文件挂载沿用现场pod spec，只换镜像；无需Caddy/root网关操作。

## 新模板准备

同一CPU模板 `68050cc3-94a0-4f31-95ba-8cefacb957fd` 已实际导入新源码版本
**`2a17498c-04fe-49b9-8f38-2e0090779614`**，job succeeded，**未切active**。
active仍为 `e4438569-8a58-40f8-a4c7-f04670f7946d`，a1/a2不重启。

新tar确含metadata脚本，上传返回官方file UUID（UploadResponse.hash），未复用旧file_id。
归档目录条目已补全并核验父目录先于文件，修正一次失败导入，失败记录保留在包内。
原有变量全部精确相同；当前源码新增的 `enable_ssd`、`jupyter_subdomain` 均为false，
不启用SSD额外挂载或Jupyter子域。没有虚构静态version白名单/改Policy数据库。

现网尚未产生新的个人磁盘用量。服务上线和新模板激活后，用户须在合适时机明确更新某个
workspace模板并重新启动，Agent才产生新metadata；不能只刷新网页或假装已经采集。
现有运行实例保持，暂未采集显示未知。不得擅自执行旧trial全stop/清理来验证。

## 用户终端步骤与已授权续接

在lab-control-01终端执行，sudo密码只在终端输入：

```sh
sudo python3 /home/jay1an/coder/development/target/prepare-portal-r23/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-portal-r23 --execute
```

预期 `imported=true, count=2, services_updated=false`。这一步仅导入缓存。
之后统筹直接续本轮已授权更新，无新worker或同范围确认：

1. `python3 deploy/coder-candidate/home-pilot-r22/operator/portal_disk_release.py publish`，
   等两个服务Ready，核对原Pod/PVC保持，再正常账号只读验新DTO及静态页面。
2. `python3 deploy/coder-candidate/home-pilot-r22/operator/portal_disk_template.py activate`，
   只切成功的新模板active，保留旧版本；不会启动/停止已有workspace。
3. 让用户验页面；实际用量的首个workspace更新/重启另择用户允许的时间，不自动中断a1/a2。

单独检查（不写集群）：`portal_disk_release.py check`。
worker本轮全部无新任务；GPU、Jupyter实连、自动周期备份等不冒充本轮通过。
保留旧NAS/NFS/default备份/兼容路由、全部数据、.kube和未提交W5文件。
