# 原W3：真实初始化准入与部署前接线

现在开始，原w3-round6-joint，只改Runtime/准入/模板及所属部署和报告。读中央ROUND21H-PILOT-READINESS及复核，已过backup parser/DTO不重写。

home_init.go生成Pod只有owner/init/claim/pvc-uid标签，真实admission.Handler.Review仍要求workspace/build/reservation标签，无init分支。先用**真实生成init对象+真实AdmissionReview handler**复现并修：仅认证Runtime服务身份，核验活动Home任务、owner namespace、PVC UID/claim、登记UID/GID、固定工具镜像和受限PodSpec。普通用户/共享provisioner不能贴home-init标签绕过；兼顾真实静态CEL/ResourceQuota，不全局关准入。

验Home用户尚无计算额度时，初始化在明确受限的管理开销下可完成，不能误开用户CPU/GPU或挤掉已有workspace。Pod名/观察证据绑定本次PVC UID/任务，不能旧Succeeded用于新卷；fsGroup真实写权限留现场，不靠预置Succeeded掩盖创建被拒。

消费W2绝对contracts/r21/HANDOFF-R21H.md小ref：实际进程target、动态PV/CSI handle、claim、自动设置desired。联合测试不固定PV名迁就W2；一条backup成功/失败保时间、RecurringJob关联/禁用保历史。W1只待init镜像全名/成品，不等导入才能做代码接线。

准备小范围部署差异：必要Policy/Runtime配置引用、独立storage角色Secret引用、init镜像、Longhorn数据面compute-only、两测试owner范围和准确前置；不写全平台新安装器，不apply/读真实Secret。真RWX/隔离/写满/恢复/连接及单T4验收步骤简短即可。报告W3-R21H。
