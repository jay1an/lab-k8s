# R21H：R21G复核、进度与下一次工作

2026-11-24，新加坡时间。已读四方R21G与W5-R21G，refs W1 1290812、W2 6f5fa9b/179477d、W3 7692d1b/1caf5de、W4 55c772c/10424fe。不重复已通过矩阵，未合流/部署产品。

## 现场恢复

三节点均Ready、可调度，metrics-server和原CPU workspace均Running/Ready。control nfs-server active，10.0.0.179:2049监听；用户重启已恢复旧Home挂载。候选控制服务均1/1。Longhorn新后端仍未部署，旧CPU工作区并未转换为SSD Home。

## 接受与待修

- 接受W5验证的真实Policy+Runtime初始化回报链及W4 producer DTO/交互测试；Home样例使用固定旧式PV名，动态PV兼容仍未通过。
- W2四项阻断确认：backup claim SQL用JOIN homes USING(owner_id)，实际homes键是coder_user_id；HomeBackupTarget无cmd/config赋值；desired缺backup_enabled/backup_frequency；Longhorn READY仍要求固定lab-home-uuid，动态PV被拒。
- 中央另发现W3部署门：init Pod没有workspace/build/reservation标签，真实admission Handler仍要求这些标签，无受控init分支；本机预置Succeeded绕过了此检查。需针对Runtime身份+活动Home任务+该PVC定义受限初始化准入，并验零计算额度下的管理初始化配额/静态CEL。旧Succeeded结果不能用于另一个PVC实例。
- W4本轮代码接受，暂停返工；真实页面联合验收再参与。

## 镜像最新事实（覆盖较早报告）

中央读取当前缓存：13份镜像config/layers按存在和长度均齐，约1.416GB，没有.part，**不重下**。但全部index.json引用的manifest均未放入blobs内容地址目录，只有根manifest.json；ref annotation还丢失longhornio仓库前缀。因此尚非可导入成品，W1本地修封装/名字并验标准读取即可，不另加SHA发布矩阵。

当前t4-01运行镜像`lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab`可供评估复用作init工具镜像；不能漏LAB_HOME_INIT_IMAGE，也不能据此宣称两compute均已缓存。

## 进度口径

以“少量用户实际使用CPU/GPU工作区、长期保留共享Home、配额隔离及可恢复备份”为100%，工程粗估**约70%**。这是建设判断，不是测试通过率；不含正式NAS采购、控制面HA/生产SLA。已有入口/身份/控制服务及旧CPU试点可用；新Longhorn改造约一半多，真实CSI/跨节点/写满扩容/备份恢复尚未验证。

剩余三段：代码接线/初始化准入/镜像封装→实际部署及两用户RWX隔离、生命周期和容量→真实备份恢复、门户及CPU/单T4连接复验。不以本机通过代替后两段，不承诺一次部署必过。

原W1/W2/W3现在并行，W2先小ref→W3组合→W5增量验；W4暂停，无新worker。提示词见`docs/coordination/workers/ROUND21H-PILOT-READINESS.md`。真实主机/集群安装留统筹与用户。
