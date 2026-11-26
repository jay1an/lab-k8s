# 原W5：W3完成后只验真实Home初始化链

等原W3-R22G与小ref后执行，沿原验收工作树；不新worker，不改产品，不sudo/SSH/真实API/库/Secret/NAS，不下载/构建镜像，不重跑旧矩阵。

先读中央docs/reports/COORDINATOR-R22F-HOME-LIVE.md与R22G-W3-init-producer.md。用户已批准并实际创建r22a/r22b，5个owner selector已覆盖，1/2Gi盘已Bound且指nas-main，但producer资源低于正常LimitRange且缺admission要求的home-uid/gid，Home尚未READY。POD_NAME已由统筹修进部署，无需重复派工。

只验：

1. Runtime真实ensureHomeInit输出→真实admission.Handler，标签UID/GID来自注册身份、与securityContext一致，request/limit满足100m/128Mi正常下限；固定镜像/当前PVC UID/Runtime SA/仅本人卷限制保持。缺label、错UID/GID/调用者仍拒，不能用手工补齐的fixture掩盖producer。
2. 实际claim语义首次task、有效LEASED后续nil，controller仍以同一有效lease观察并在Succeeded后回报；未完成不READY，过期/409/410重领不冒用旧lease/attempt或旧PVC Pod。

报告docs/reports/W5-R22G.md写准确ref和目标结果即可。通过只是本机修复，镜像与现场初始化由统筹继续原授权阶段；不要声明真实Home/CPU/备份已经过。W1/W2/W4暂停。
