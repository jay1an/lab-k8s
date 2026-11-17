# R12F 实际页面更新与待部署采集

本目录区分已执行与待执行配置；不重放 A0/A1 账号或数据库初始化。

## 已执行：候选 Portal

- `lab-portal-candidate/lab-portal-static-r12f` 提供本次 HTML/JS/CSS 三个文件，约 329KB；实际 ConfigMap 在中央 `target/review-r12f/portal-static.yaml`，不将编译后的 JS 复制进 Git。
- `portal-deployment.patch.json` 是实际 Deployment 覆盖层。原 Nginx 镜像不变，新增只读 projected volume，将三个静态文件和 `lab-portal-identity/identity-config.json` 挂到站点目录；原 cache/tmp/run 卷保留。
- `portal-identity.json` 已写入现有身份 ConfigMap，正确版本与固定 issuer/client/退出地址生效。
- `coder-support-links.json` 已写入 `lab-coder-official/coder-env` 并重启 Coder，但社区版实际页面未显示，仍待前端导航补丁，不能将它计为已完成功能。
- 更新后真实 HTTPS 浏览器 10 项及六服务 Ready 已验。入口仍为 `https://coder-candidate.lab.internal/lab/`。

## 回退本次页面覆盖

实际更新前备份在中央 `target/review-r12f/{portal-deployment-before,portal-identity-before,coder-env-before}.json`，0600。仅由统筹按其中原值恢复 Portal 的 volumes、首容器 volumeMounts 和身份 ConfigMap；Coder support-links 如需撤销，恢复该键的原值后重启 Coder。不要用旧清单覆盖其它现网字段，不删除 Namespace、数据库或 PVC，不恢复旧演示。

## 已试部署，现已暂停：计算节点采集

用户已在 Mac 终端完成两台计算节点导入；统筹从两个 Node 的实际镜像缓存验证精确引用存在，随后创建 Namespace/SA/Role/RoleBinding/DaemonSet 五对象。`gpu-collector.initial.yaml` 是当时初版清单，**保留为证据，不可直接重新部署旧镜像或解除暂停**。

两 Pod 均非 root、只读根、零重启，首次真实采集得到四张 Tesla T4、每卡15360MiB，浏览器实际渲染/退出4项通过。运行时当次指标约每节点0.003核CPU、3MiB内存，GPU requests/limits均无申请；没有做训练性能对照。

真实第二次更新失败：先读出 resourceVersion 却仍 POST，API 返回500及 `resourceVersion should not be set on objects to be created`；去掉版本的同名 POST 正常409。旧的模拟 API 未覆盖创建路径这条校验，dry-run也未触发存储层检查。

已应用 `gpu-collector.hold.patch.json`，增加不匹配任何节点的 `lab.example/telemetry-hold=r12f-update-fix`，当前desired=0、Pod=0。只暂停本次新采集，不删除首轮样本、其它资源或用户数据。页面保留的旧样本会按实际时间标过期，不能将其当持续新数据。

[原W1补充任务](../../workers/R12G-W1-final-wiring.md)现包含发布逻辑和有真实API语义的测试。统筹待源码通过后重建修正镜像、准备更新导入，再显式移除hold并核对两次真实更新。**仅apply新清单未必移除额外hold键，必须明确处理。** 不重复导入本目录旧R12F镜像，不重跑A0/A1，不恢复旧遥测。

证据在中央 `target/review-r12f/`：`gpu-live-acceptance.json`、`gpu-first-live-errors.log`、`gpu-post-existing-probe.json`、`gpu-live-metrics.json`、`gpu-browser.json`。首次页面通过不代表持续采集通过。
