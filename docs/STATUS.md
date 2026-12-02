# 当前状态

更新2026-12-02；中央 `/home/jay1an/coder/development`，分支 `integration/review-round6-closeout`。
旧状态全文：[历史归档](coordination/history/STATUS-before-r34j.md)。历史“本地密码/emptyDir/Scratch”不是现网。

## 本轮核实

- 两计算节点均Ready，镜像清单均有 `lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed`，用户无需重复导入。证据target/prepare-gpu-r33l/checks/node-import-observed.json。缓存就绪不代表GPU工作区/CUDA已验。
- 控制.205当前enp1s0/10Gbps/MAC7c:b6:11:15:af:06，Intel82599ES/ixgbe，旧enp2s0 down。PCIe Gen2 x4可容纳单10G带宽；计算节点25Gbps为用户先前观察，本次免密SSH不可用，未重新读其NIC。
- 用户288.6MB/s是10GB归档的SCP传输，约2.31Gbps；未取得传输当时CPU/磁盘/重传指标，尚不能确定SSH、磁盘还是链路限制。
- 当前负载低，可用内存约10GiB，磁盘不忙，API一次读取0.038s；到两计算节点/NAS各3次ping，均值0.18–0.26ms、无丢包。短测不能代表满带宽。
- Codex近一小时10次模型列表刷新超时，并有后台attestation/analytics告警，不能据此认定生成请求失败。本次模型输入约8万token；旧AGENTS/STATUS分别168413/74178字节，已原样归档并缩短入口。未改全局模型/推理/代理设置；以后减少历史读取/重复QA/大输出，保持目标测试。

## R34：Policy已上线，管理员迁移门控已开启

W2 `635c2c5` 已合流为 `ae663eb`（报告/契约 `4b4a216`）；W5原报告/QA原样提交 `95fd559`。
中央 `python3 scripts/review/r34j-ready-review.py` 实际11项通过、0失败，无skip：
platform_admins权威来源正反例、begin/switch/abort拒绝无状态变化、UID/GID10000正常登记、
实际Policy HTTP + Runtime controller初始化/READY、100GiB和管理员审计。证据target/review-r34j/review.json。
自有PG/进程均清理；只有旧源Home为合成fixture SQL，目标identity/init/READY走正常接口。
Kube/CSI替身仍属协议验证，未验证现场物理挂载；真实迁移尚未开始。
[统筹验收](reports/COORDINATOR-R34J-ACCEPTED.md) · [W2报告](reports/W2-R34J.md) · [W5原报告](reports/W5-R34J.md)。
本次W2/W5任务关闭，W1–W5暂无新任务；不用因缺现场证据再次派worker。
单Policy更新包 `target/prepare-policy-r34k` 已构建（源3f97d2c），镜像acb5ce5f…，约182MiB；复用旧基础镜像，无下载。
默认导入检查、单Deployment镜像补丁server dry-run/prepare/check通过，保护24PVC/0运行工作区。
用户count1导入marker已核实；已备份Policy库（104522B/custom，目录项验证通过），发布acb5ce5f…并Ready，schema27已存在。
实际正常OIDC：r8-admin保持管理员、r22a/r22b保持成员且Home READY，匿名/me=401；24PVC UID/spec保持，无工作区重启。
当前 `target/prepare-admin-empty-r34l`：10000/10000/r8-admin已正常登记，真实CLI begin进入COPYING；旧canonical claim/PV/目录未改，新Longhorn卷未创建。
**等待用户终端sudo运行包内tools/check_empty_source.py，确认本门控窗口源目录仍为空。** 仅管理员暂不能新启动工作区；登录/管理与其他用户保持。
此脚本只读固定目录及/data元数据，保存receipt，不读文件内容/删除/改权限。需uid/gid10000、0700、原/data UUID且完全空；失败则保留旧盘停止。
根检查通过后统筹核nonce/迁移创建时间及实际COPYING，再受控替换canonical PVC；短暂停Runtime避免旧NFS投影竞争，finally恢复，不临时扩Quota、不建过渡PVC。
[本轮上线/窗口记录](reports/COORDINATOR-R34L-STAGED.md)。
GPU两节点缓存已就绪；本次不更新模板、不自动启动GPU工作区或重启用户实例。

管理员r8-admin UUID913005cc-de2e-4ecc-a987-8dd770bcaf98，旧Home UID/GID10000、100GiB、0700且完全空。
[用户root元数据](coordination/evidence/R34/control-host-metadata-20261202.json)。home_identities原缺失，现已正常登记10000/10000/r8-admin；initialized仍false，等待新卷正常初始化。
受限对象deploy/candidate-artifacts/legacy-nas-r34/admin-empty/：100GiB/RWX/Retain/单副本/nas-main；门控内保留旧PV和目录，受控替换同名canonical NFS claim，不做200GiB临时额度或通用非空复制。
现场已begin/COPYING；尚未switch/删claim/新建卷/迁盘。旧PV和数据继续保留，需本窗口源盘检查结果后才能替换claim。

用户已批准迁r8-admin、删旧r8-member及明确无用试验；r22a/r22b不动。旧备份约237KiB待转NAS独立归档目录并读回，不能混入nas-main结构。旧PV/default备份目标/兼容路由依赖仍在，10.0.0.179不能停。代码已通过，继续准备现场包，不重复申请已有范围授权。

## GPU与镜像分发

离线冻结157984982c80f0e5b4789fc78c7eb52926bf1709；两UID NSS/Home、Torch/CUDA Python导入、Jupyter/浏览器VSCode HTTP、只读根、准确镜像引用已验。10.79GB归档复用，无新下载；两节点缓存现已核实。
真实单T4 Grant/GPU模板/工作区/CUDA运算及额度释放尚未执行，现有CPU模板/用户实例不自动变更。

后续建议私有OCI registry：构建push，仓库文件落NAS，节点按缺失层拉取并缓存。本轮未部署registry，不假设NAS设备可直接运行服务；registry若放控制节点，数据分发仍受控制节点10G链路约束。NAS不会替代运行时本地层。

## 现网基线

- 官方Coder2.38.7/OIDC，独立持久PG、Policy/Runtime/Resources/中文Portal。门户https://coder-candidate.lab.internal/lab/、身份域名idp-candidate.lab.internal均指.205。
- 部署Policyacb5ce5f…（R34K）、Runtimed1c59d23…、Portala50d213b…；schema27已部署，实际迁盘待源检查。
- CPU模板68050cc3-94a0-4f31-95ba-8cefacb957fd，发布版本9d821070-0147-4519-b58e-527049e8a7cd；用户实例是否更新需逐个观察，不自动重启。
- r22a UID31011/Home1GiB；r22b UID31012/Home100GiB。Longhorn1.13 V1单副本RWX、Retain、可扩容，数据在计算/data/longhorn；Stop/Delete均保留个人盘。NAS公共/datasets、/models只读；无新Scratch。
- 三节点Ready，两计算节点各2T4；NAS.201外部NFSv4.1:/nas、配置30000000MB/实测约28.61TiB，不加入K8s。nas-main在真实NAS，default旧目标仍是控制/data/lab-longhorn-backup。network-current.json部分NAS初次接入字段为历史观察，目标以实际查询为准。
- 公网入口、Tailscale自动接入、GPU真实试点及私有registry尚未验收/部署。用户现有工作区和数据保持。

## 协作

统筹指导/审查/QA/已授权现场集成；worker不root不写现网。只测新增/受影响功能，不例行全SHA。缓存/大陆可信源优先、总下载限速5MB/s。小轮本地提交，大进展验收后推工作分支，main不自动更新。
