# R21M：本机收口通过，基础试点已备待确认

2026-11-24，新加坡时间。W5-R21L最终通过；已将W2 95d0bc1合入中央为2a4a57b，并重建Policy成功。R21L settings内嵌任务已复用同一公开白名单，主链按已有W5结论接受，不重跑全矩阵。

当前三节点Ready、NFS active，原CPU workspace恢复，Longhorn尚未部署。原worker功能任务关闭，无需新worker/小修轮次。中央现有来源为W1 f26e369、W2 95d0bc1、W3 a7b2508、W4 10424fe，数据/未提交报告/.kube保留。

## 准备完成

`target/prepare-longhorn-r21m-foundation`：14镜像归档约3.16GB、chart、values、SC、inputs.json、准确cluster-commands.json及主机脚本。复用现有归档，本地硬链接未重新下载。control只读/data UUID/NFS预检通过；两compute SSH需终端登录，未声称实际前置就绪。

官方chart离线渲染63文档（含28 CRD及hook），追加全局系统组件compute selector；W1 SC share-manager明确lab.example/role:compute。默认SC关闭、单副本/Retain/可扩容保持。渲染结果不是已创建对象。

运维脚本只准备固定三台主机：错主机/UUID/根盘回落/只读数据拒绝，包安装后再次核对挂载；执行需root；未注册非空目录不接管；镜像导入核实全名，匿名init归档按实际内容引用补别名。私有APT USTC来源/限速/不全局改代理；control仅加独立备份导出，保旧Home。护栏测试10/10通过。

本阶段新增依赖/内核模块、镜像缓存、专用目录/NFS导出及新Longhorn/CSI/SC，超出此前已执行阶段；按约定实际root/集群变更需联合确认。具体范围与命令见[OPERATOR](../../deploy/platform/longhorn/OPERATOR.md)。尚未sudo、导入、创建/data目录、改导出、设置节点资格或安装Helm。

用户确认基础阶段后执行主机步骤，再由统筹核对并部署CSI。现有Home暂不转换；两owner RWX/容量/备份恢复与Portal/终端/GPU实测另按就绪情况推进。无额外SHA/旧回退包。
