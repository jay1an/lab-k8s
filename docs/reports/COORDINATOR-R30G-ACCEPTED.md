# R30G 功能验收通过；镜像已备，待原 W3 接持久采集与发布入口

2026-12-01，新加坡时间。W1 4a0a595 已验收，与其 R30/R30F 合流至中央产品冻结点
`a3e2994ce1bb3bd93322e39332673e72a1ccf299`。W2/W4 的已验修订亦在同一冻结点。

## 实际验证

- 中央独立 observer 4 项与存储模块 4 项目标测试通过。
- 实际 W1 build → W2 HTTP handler + 自有随机 PostgreSQL，5 个场景全部通过：NFS 真0、
  Longhorn location-only、NFS读取失败仍发有效位置、合法location-only正例、PV/handle不同仍保登记卷名。
- 缺失/null用量拒绝、错误请求不部分写位置、原NFS API正例仍通过，无 skip。
- 发送器两回环地址302负例通过，第二地址0请求、0合成凭据接收；CLI Node正确映射到longhorn.io。
- 合流前端4文件9项通过，正式类型/契约/fixture及production构建通过。
- 包外cwd /tmp、无专门LAB_STORAGE_REPO配置时，七文件observer-source可正常导入并--help。
- 测试只用合成数据/隔离库，均清理；没有真实quota读取、真实采样上报或用户文件访问。

## 已备产物

`/home/jay1an/coder/development/target/prepare-storage-r30`：

- SOURCE_REF 为冻结点；两份缓存构建OCI，无下载，总约199MiB。
- Policy d13658a9…（65532:65532）、Portal 2da2f206…（101:101），均linux/amd64。
- Portal metadata：production、fixture=false、dirty=false、source_verified=true。
- contexts、images.json、observer-source均已具备；尚无最终host安装/发布PLAN，不可直接部署。

## 尚需的部署接线

原W3按 `docs/coordination/workers/R30H-W3-observer-operations.md` 准备只读后台与上线脚本，
复用现有镜像和observer。包括旧NFS内核配额只读权限、Longhorn最小只读身份、受信当前Home
targets、60秒采样、私有凭据、等待新API的启动顺序，以及migration0026前的Policy私有备份。
尽量让用户只做一次终端sudo导入+安装，中央随后更新两服务，后台自动开始而非反复要求sudo。
worker不执行root/集群写或读取真实凭据，最终仍由中央填写真实输入并验收操作包。

当前只读刷新：20份PVC、0个运行workspace Pod。控制节点到Policy internal ClusterIP:8100可达，
旧GET观测路径404。不能沿用旧“两运行Pod”基线或为测试启动工作区。

现场仍Policy/Portal R29，新增migration0026未执行，observer未安装。r8-admin未知用量还不会
因源码验收而自动消失。未迁移/扩容磁盘、改NAS/网关/网络或启停用户工作区。
W1/W2/W4本轮关闭，下一步只原W3集成；无需新worker、W5轮次或当前用户终端操作。
证据 target/review-r30g/{producer-cases,sender-result,node-resource-result,policy-producer-chain}.json/log
及 prepare-storage-r30/checks/portal-build.log。
