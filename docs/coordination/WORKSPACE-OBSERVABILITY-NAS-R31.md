# R31：扩容观测、工作区资源视角、启动耗时与 NAS 公共数据

2026-12-01。统筹本轮只读核实并编写原 W1–W4 的任务；未部署、改配额或启停工作区。
共同已验收基线 ee26138；源码/提示词本地 Git 提交，未推送 main。

## 现场事实（避免沿用历史状态）

- 3节点Ready。20份PVC保持。用户已自行启动B的 harlequin-caribou-9，当前有1个运行
  workspace Pod（UID 1d29de88-a6e3-4634-9d33-3b52adedab96，t4-02）；不再使用旧0运行基线。
- B个人PVC请求及status均100Gi，Longhorn spec.size=107374182400、healthy/RWX/single replica。
  普通用户容器内 df -B1 /home/r22b：total=105607331840（约98.4GiB）、available=
  105590554624（约98.3GiB）。扩容与文件系统已生效，无需再resize/删Pod/重建PVC。
- 先前页面来自11月29旧Agent样本（约1.9Gi总量），并非扩容失败。现运行后正常/me.home
  已有新fresh的98.4/98.3Gi样本。页面READY状态缺周期刷新，且旧几何的available/bar
  没有和“当前100Gi容量”分开，交W4修。新用量样本时间不能被位置观测或请求时间续期。
- 当前Pod requests/limits CPU=8、memory=16Gi、无nvidia.com/gpu；内核cpu.max=800000 100000，
  memory.max=17179869184；cpuset=0-27仅为可调度拓扑，不代表给了28vCPU。容器普通用户
  无/dev/nvidia*，当前CPU镜像没有nvidia-smi，不能借此宣称其他GPU工作区隔离已验。
- cgroup约1秒轻量读样：CPU约0.0078vCPU，memory.current约233MiB（含文件缓存）。实际
  Coder二进制stat输出CPU约0.029/8 cores、内存0.178/16GiB（其口径不同，不混算）。
  Coder stat cpu/mem默认已容器感知；不要凭猜测加不存在的--container或判模板错误。
  二进制位于/tmp随机目录，普通kubectl exec PATH找不到；统一workspace-status应解决入口。
- 普通top/lscpu的硬件总量可能来自宿主，进程列表仍有PID命名空间隔离；不等于cgroup额度
  未生效。df -h根overlay显示共享后端总量，不是可写个人容量；个人盘用df -h "$HOME"。

## 本次启动时间线（UTC）

| 时点 | 实测 |
| --- | --- |
| Coder job开始 | 11:18:24.873 |
| workspace Pod创建/调度 | 11:18:39 |
| share-manager创建 | 11:19:09 |
| share-manager进程运行 | 11:19:10 |
| share-manager Ready | 11:19:20 |
| workspace AttachVolume成功 | 11:19:24 |
| workspace容器运行/Ready | 11:19:25 |
| Coder job完成 | 11:19:41.851 |
| Agent ready | 11:19:47.827 |

完整job约77s；用户56.07s是apply阶段，不混为完整任务。Pod创建到Ready约46s，其中45s
在卷附加完成之前。所有镜像均节点缓存命中，无重下载。RWX需Longhorn NFS share-manager
启动，能解释冷启动有额外等待，但不能将创建后30s的share-manager空档直接认定不可优化。
W3读事件/必要脱敏日志定位；不为测速重启用户Pod，不删share-manager、缩锁恢复期、跳卷Ready
或默认常驻keepalive。正常准备数十秒不必然故障，单样本不承诺长期SLA。

## 设计与工作范围

1. W1交普通用户workspace-status（文本/JSON、可watch）和workspace_runtime_v1固定样例；
   cgroup CPU差分/限制、memory.current/limit、只枚举可见GPU UUID/显存/利用率、Home statvfs。
   不挂宿主/proc、socket、额外权限，不用节点fallback，未知/0/无限分开。
2. W2交本人workspace/{id}/usage的additive契约及Policy只读适配；从当前build/Agent
   metadata读取，保owner/workspace/build隔离、原时间、5s预算，不做列表N次采集、开新高权token
   或把可伪造观测作为授权依据。现有/me.home观测算法不重做。
3. W3做启动分段、模板metadata/CLI接线和NAS公共静态PV/PVC候选；W4做个人磁盘正确历史
   展示/刷新和工作区CPU内存/GPU运行卡。原模板中的coder stat cpu/mem已可复用。
4. NAS现192.168.1.201，仅外部网页管理，不入K8s。先复用/models、/datasets，分别只读
   挂/nas/models、/nas/datasets；不挂整个/nas和备份目录。archive按项目ACL另做。由CSI/kubelet
   挂载，不放开工作区直接连NAS:2049。Policy只登记服务端批准的公共claim，准入须拒改成rw、
   其它owner Home、任意NFS/hostPath。首轮仅A/B。99:99目录权限需只读/写拒绝实测，不递归改权限。
5. NAS挂载、模板/镜像新版本和权限变更本轮仅准备；真实发布由统筹按具体清单推进，节点sudo
   仍由用户终端操作。既有工作区不会自动得到新模板挂载，须用户择时正常停止/更新/启动。

## 指标固定语义（W2先固化字段，W1/W3/W4消费）

workspace_runtime_v1 schema_version=1：owner/workspace/pod关联；CPU limit_vcpu、usage_vcpu、
usage_percent_of_limit；memory limit_bytes、used_bytes及明确current含缓存口径；gpus数组
uuid/model/memory_total_bytes/memory_used_bytes/utilization_percent；disk path/volume及
三个byte字段。各子来源独立status/null，外层collected_at来自官方Agent metadata。服务端
用受认证的当前owner/workspace/build/Agent校验；采样不授予权限。0 GPU只在配置及可见性
核对成立时显示未分配；GPU采集异常为unknown，不能兜底显示节点全卡。

## 发送顺序

四份可同时发给原W1–W4，无需新worker。

| worker | 立即可做 | 最终依赖 |
| --- | --- | --- |
| W1 | CLI/采样器与边界测试，尽早交样例 | 与W2契约对齐 |
| W2 | 小契约先交、合成接口/权限测试 | W1实际JSON与W3当前Agent；公共claim配置等W3 |
| W3 | 启动分段与NAS渲染/准入候选 | 模板统计接线等W1、公共claim接W2 |
| W4 | 历史磁盘/刷新与运行卡fixture | 最终LiveApi联调等W2 |

先W2契约→W1样例→W3模板/W2适配→W4真实接口；NAS候选和启动分析可独立推进。
四方产物合流后再给原W5定向验收，本轮不提前发W5或自动联系worker。不得把fixture、
静态资源规格或宿主机器统计当成真实GPU/工作区运行验证。

## 主要验收

- 扩容100Gi与历史1.9Gi不误导；新采样后自动收敛；状态/来源/时间同一组，0与unknown区分。
- 每workspace CPU/内存采样与容器cgroup一致；CPU百分比相对限额；同owner多实例不串样。
- 0GPU无宿主设备；真实GPU正对照需获批试点，核UUID/型号/显存且他人GPU不可见。
- NAS datasets/models可读、写被拒，Home可写，备份目录和其它用户磁盘仍不可达。
- 启动优化须有分段依据，保卷就绪、数据与用户当前Pod，不用重启既有实例证明提速。

## 来源与本机证据

现场脱敏读数在 target/review-r31/{workspace-system,cgroup-sample,longhorn-volume,
share-manager-timing,member-home,workspace-builds,workspace-network}.json，真实凭据不入Git。

- [Kubernetes资源限制](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)
- [Linux cgroup v2](https://docs.kernel.org/admin-guide/cgroup-v2.html)
- [Longhorn RWX结构](https://longhorn.io/docs/1.13.0/nodes-and-volumes/volumes/rwx-volumes/)
- [Longhorn扩容](https://longhorn.io/docs/1.13.0/nodes-and-volumes/volumes/expansion/)
- [官方Coder容器统计示例](https://github.com/coder/coder/blob/main/examples/templates/kubernetes/main.tf)
- [NVIDIA设备插件](https://github.com/NVIDIA/k8s-device-plugin)
