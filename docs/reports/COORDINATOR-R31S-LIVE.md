# R31S：最后查询异常已上线，R31本轮收尾完成

2026-12-02，新加坡时间。核对用户新R31S包的真实导入marker：count=1、role=control、镜像94a77d30。单Policy check/publish成功，镜像就绪；仅替换Policy镜像，现有公共批准配置保持，没有再次部署NAS/模板或启动工作区。

## 正常会话现场检查

实际执行`scripts/review/r31s-live-check.py`通过：

| 检查 | 实测 |
| --- | --- |
| 匿名查询用量 | 401 |
| 认证用户查询随机不存在/未绑定UUID | 404，原500关闭 |
| 本人已登记工作区用量 | 200，workspace ID匹配 |
| 另一成员查询同一正对照工作区用量 | 404 |
| 管理员及两成员的正常OIDC身份、角色和/me | 三者200、Home READY |

本人正对照为当前停止的工作区bed3deb4-e618-4b2b-86f4-5e4022e4d9aa，因此usage.status=unavailable；未制造fresh或零用量，也没有为了复验启动它。真实运行采样、SSH和NAS目录读写拒绝已由R31R临时工作区验证，本轮不重复。

## 保持项

- Policy实际为`localhost/lab-policy@sha256:94a77d308791b3d595f18bd33fbbcf80a13bfdf2241e97a870a8f1ab51a9c24c`，Ready=1。
- Runtime与Portal的Deployment UID、完整Pod配置和镜像均与更新前一致。
- 原24份PVC的UID/spec保持，四份公共NAS PVC仍Bound/ReadOnlyMany；A/B公共Quota全部hard字段与此前收敛值一致，个人容量仍1Gi/100Gi。
- 当前0运行用户工作区，新模板仍69d92772-2fa8-496f-a95a-18ea5884b67e；两份原observer均active。
- 无数据库迁移、observer安装、网关修改、工作区启停或个人文件操作，无需用户再次sudo。

证据：本机ignored `target/prepare-policy-r31s/checks/published.json`、`evidence/live-check.json`，以及既有R31Q/R31R证据。没有重跑旧全平台矩阵或全包SHA。

## 本轮完成与GitHub

R31的CPU/内存/个人盘运行观测、终端workspace-status、扩容历史显示、受控公共NAS只读挂载和计账配额，以及最后无绑定查询异常已收尾。所有worker暂无任务，进入用户页面体验检查；已有工作区由用户择时更新模板并启动，才得到新metadata/CLI及公共挂载，不自动替换旧实例。

完整产品源码已在[GitHub工作分支](https://github.com/jay1an/lab-k8s/tree/integration/review-round6-closeout)，远端已核对的保存点17fc6b1c466965d5034a945751869a18978ac31b包含本次生产3845fb1的全部修订；main未改、未创建或合并PR。这条现场结果及新验收脚本属于后续小轮记录，仅本地提交，按用户要求不再次推送。

真实GPU工作区正例、用户浏览器视觉和实际模型吞吐不因此声称完成，仍按后续明确需求联合验收。
