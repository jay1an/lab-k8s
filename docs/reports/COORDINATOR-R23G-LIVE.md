# R23G已上线，进入用户页面验收

2026-11-26。用户终端已导入两镜像，统筹按原授权完成发布及模板激活，无新worker。

- Policy与Portal各自新Pod Ready，只改两个image；网关、认证配置、预算与个人文件保留。
- 全部20PVC UID/spec及2个运行workspace Pod UID与发布前相同，未启停用户工作区。
- 新CPU模板版本 `2a17498c-04fe-49b9-8f38-2e0090779614` 已真实切active；旧e443版本保留。
  同模板、原变量相同，两个新增可选开关均false。没有修改或伪造静态版本白名单。

## 实际用户接口与公开资源

- 两名成员分别走正常HTTPS OIDC新会话，Coder/Policy UUID一致；匿名 `/me` 401。
- r22a的a1/a2仍running/connected，各spec实际为1000m/2147483648B，即1vCPU/2GiB。
  激活后两者 `template_outdated=true`，仍用原e443构建，正常连接不受影响。
- 两人Home仍READY，`disk_usage=unavailable`、三个数值null、observed_at=null；
  `/me/home`本次分别0.103秒/0.066秒，没有等长连接或填假0。
- r22a最近整盘快照备份仍READY，提交08:18:27.906196Z、快照08:18:33Z、
  完成/上次成功08:19:06Z；本地新加坡时间16:18:27/16:18:33/16:19:06。
  未新建备份、改自动设置或把排队时间当成功时间。
- r22b原实例仍stopped，版本旧，spec无匹配当前build证据则null；不冒用旧binding。
- 正式 `/lab/` HTML和两个新JS/CSS资源200；公开build metadata匹配本次准备的
  production、source_ref=5d7891856fa0、dirty=false。前端本机交互回归见READY报告；
  本轮没有可用的真实浏览器自动化环境，视觉验收由用户刷新页面完成，不冒充已截图验收。

证据：`target/prepare-portal-r23/checks/published.json`、`template/activated.json`、
`evidence/live-user-api.json`、`evidence/public-build.json`、`evidence/post-activation.json`。

## 真实磁盘用量首验仍待用户择时

旧运行实例尚无 `personal_disk_usage_v1`，所以页面应显示“暂未采集”，而不是0。
需要用户在合适时间明确允许某一个workspace更新到新模板并重启，才能实测fresh/数值。
另一个可保持运行，同一个个人盘保留。**本次没有该重启操作**，不因普通“ok”自动执行。
不重跑旧trial全stop/清理、存储/NAS矩阵；不扩预算，不动旧NFS/default备份/兼容路由。
W1–W5均无新任务，GPU/Jupyter实连/自动周期备份等不包含在本次通过范围。
