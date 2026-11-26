# 原W3：修真实Home初始化producer，两处接线与租约进度

沿原工作树/分支91cf32d继续，不新worker/分支，不sudo/SSH/真实API/集群/库/Secret/NAS/用户文件，不下载或构建镜像。只改services/lab-runtime中本次Home初始化/必要定向测试及自己的报告；不要覆盖中央部署/操作器。

用户已明确确认完整R22F试点。统筹已真实创建普通OIDC成员r22a（0a985f29-705f-46bb-bf6d-caf0e8915d62，UID/GID31011）、r22b（ad3c6499-6743-4726-b209-836922715c87，31012），登录同UUID/非admin已过。5个selector与Runtime实际owner并集已生效；lab-home-longhorn已按已批范围同名重建，新1/2Gi RWX PVC均Bound且Volume选nas-main。Home仍PROVISIONING，不能伪造READY。旧6PVC、NFS/default/用户额度保持。

统筹已补实际部署与中央deploy/lab-runtime/deployment.yaml的POD_NAME Downward API，否则WorkerID为空不会领任务；**不需要你返工这一配置，不回退实际4owner/POD_NAME**。

实际阻断（生产源码与现场一致）：

1. home_init.go ensureHomeInit生成request 10m/16Mi、limit50m/64Mi，而现有正常用户LimitRange最小100m/128Mi，真实API403。修producer资源使request与limit满足该下限，limit>=request；不要降低LimitRange/ResourceQuota、放宽准入或人工创建初始化Pod。
2. 同一producer labels缺 `lab.example/home-uid` 和 `lab.example/home-gid`，但真实admission/handler.go reviewHomeInit要求这两项；旧admission测试手工补齐label所以漏测。将可信注册UID/GID以十进制字符串随producer输出，并与Pod/container securityContext一致。保持owner/claim/pvc-uid、固定镜像、Runtime SA、非root和只挂本人盘的保护。
3. 实际ClaimHomeTask对有效LEASED返回nil，processHomeTask每轮重新claim且不保留task，使PVC绑定/Pod运行后要空等5分钟租约才能推进。局部复用当前有效Home task持续观察（可参考pendingBackup），完成/失败/过期/409或410时正确清理再领；不改Policy租约/不抢租约、不把pending当READY，不把旧代Pod当新PVC证据。

证据只读在中央 `/home/jay1an/coder/development/target/review-r22g/`：live-limitranges.json、corrected-init-shape.json、corrected-init-dry-run.json。后者仅标准server dry-run，以Runtime SA身份检查补齐labels及100m/128Mi后的shape，exit0；未真正创建Pod，不代表Home完成。你只能读该有限证据，不读private账号文件。

必要小回归：**真实ensureHomeInit生成的对象**穿过真实admission.Handler（HTTP AdmissionReview也可），并满足真实project/fixture LimitRange；不能拿手工已补齐的initPod代producer。验证缺/错UID/GID、其它调用者仍拒。claim首次返回task、后续返回nil且租约仍有效时，控制器须继续观察并在真实Succeeded后回报；过期/重领不使用旧attempt/lease。只测本链，不重跑R21/认证/GPU/NAS/selector全套。

交最小ref与docs/reports/W3-R22G.md。原W5随后只验这条producer链；统筹只重建一个Runtime镜像、在同一已授权阶段续接现有任务，不重建/迁移个人盘、不再申请同范围许可。
