# R12G：实卡持续采集已恢复并验收

2026-11-17，新加坡时间。用户已完成两计算节点修正镜像导入；统筹核对实际缓存后执行 `resume-collector.executed.patch.json`，原子替换旧镜像并显式移除 hold。此 patch 已执行，保留为记录，不要再次运行。Namespace/SA/RBAC 复用，没有清空样本。

## 实际运行

- `lab-gpu-telemetry/gpu-collector` DaemonSet 为 desired/updated/ready=2；两个容器 UID65532、只读根、零重启，无 GPU requests/limits。
- 镜像 `localhost/lab-gpu-collector@sha256:78c2fe00a869a6ce5d3b579ca7b6471a08ab0aefebd6e8908253acfb87869460`，`gpu-collector.desired.yaml` 是本次目标配置。
- 两个节点各2张 Tesla T4，每卡15360MiB（15GiB）；四个真实UUID互不重复。每节点连续观察3轮，resourceVersion和observedAt持续前进，间隔约30秒；日志无发布错误。
- 当次容器指标约每节点0.002核CPU、3–4MiB内存；这是运行采样，没有做训练性能对照。
- 实际HTTPS门户浏览器6项通过：真实登录、三节点、四卡、两计算节点遥测fresh、逐卡显存/利用率数字、完整退出；无请求拦截或TLS绕过。计算汇总物理GPU=4、型号Tesla T4×4、已申请GPU=0；来源显示最新，逐卡数据/用量条已目视核对。

## 证据与后续

中央 `target/review-r12g/`：`gpu-live-acceptance.json`、`gpu-real-observations.json`（3轮真实样本）、`gpu-live-snapshot.json`、`gpu-browser.json`、`gpu-live-metrics.json`、`gpu-ds-live.json`；截图 `resources-four-real-gpus-expanded.png`。此前 `real-api-publisher.json` 是合成SMI+真实API的回归，此次上述结果为真实节点/真实显卡。

W1本轮关闭。W4导航/无GPU逐卡按钮仍待新交付；本次不启用Home、配额准入、模板或CPU/GPU工作区，也未改变网关。逐卡分配状态/权限标签仍缺工作区/授权映射证据，显示unknown；不会因利用率0%就假定可申请。

若需停止，仅向本DaemonSet添加既有hold选择器暂停这两个Pod，不删样本、Namespace、用户数据或其它控制器。旧R12F镜像有持续写入缺陷，不回滚到它继续运行；候选数据库和旧平台数据保持。
