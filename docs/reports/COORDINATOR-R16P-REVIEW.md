# R16P 关键功能验收通过，转入 SSD 实盘试点准备

2026-11-23（新加坡）。已读 W2 `e9262a6`（产品 `2514f75`）、W3 `fb458dd`（产品 `328fb9d`）和中央 W5-R16P.md。W1固定 `2817c38`。本轮接受下述范围的代码/合成证据，开始准备可审阅的安装包；没有实际安装、集群写或产品合流。

## 关闭本轮功能返工

W5报告及QA源码已核对：两个用户的SSD空间/任务由真实管理员API创建，原生Runner处理，实际Controller在fake Kube建卷、观察Bound并回报；真实helper/离线模板的SSD消费者、无SSD旧CPU兼容已有证据。Home/身份fixture与fake Kube/quota/NFS边界明确。

统筹对最新ref独立抽查：

- 自动同步资格查询和真正loop两个目标通过；开启产生任务、手动自动单活动，原任务完成后关闭并推进30天不产生新任务。旧SQLSTATE42883关闭。
- 个人盘保留目标通过，并增加了 `released=true` 与 reservation实际RELEASED的断言，排除只返回200但未释放的误判；SSD/claim/PV标识、个人文件、Home和另一个workspace binding保留。
- 原Controller初建恢复/进入增长两目标保持通过。
- 管理员配置class的PV/PVC渲染、classed增长及旧空class增长零写拒绝三个目标通过。

证据：`target/review-ssd-native/run-54937386/` 的 `flow.log`、`retention.log`、`classes.log`、`class-manifest.log`；Controller原两项为 `target/review-ssd-runtime/run-b82472ef/`。自有随机库DROP、独立PG最终停止。class项目测试第一次归档缺deploy文件而失败，补入同一固定ref的部署文件后单独复跑通过；已修共享runner归档依赖，没有改产品或把路径错误计为产品缺陷。

保留测试覆盖的是实际观测/释放接口下的逻辑关联和临时文件，不声称已执行真实Coder stop/delete、真实Pod挂载或NAS保留。完整实盘仍需下一阶段验证。扩容的class/config程序连接已具备，试点实际产物必须明确选择 `lab-ssd` 并包含相应StorageClass/CSI能力；不能沿空默认值就宣告支持。

## 下一阶段做安装准备，不重复功能返工

固定候选来源：W1 `2817c38`、Policy `e9262a6`、Runtime/CPU模板 `fb458dd`、已接受Portal `0b3cde2`。现网版本尚未更新，不从“worker都完成”推导已部署。

[R17准备安排](../coordination/workers/ROUND17-SSD-PILOT-PREP.md)：现在只发原W1主机执行器包、原W3平台组合包，两份并行。原W5等两包交付后做最后安装/回退包验收；W2/W4暂停。本次是从功能开发转到交付准备，不新开worker或重跑旧认证/Home/GPU/SHA矩阵。

W1现有 `deploy/storage/ssd/install-ssd.sh --execute` 仍是显式阻断的占位hook，尚没有可运行的主机安装流程；需要形成具体的只读预检、真实入口/配额/NFS/备份挂载核验、安装和保数据回退。W3需把控制镜像、迁移预检、选定class/CSI、受限namespace/网络、模板helper及身份注册输入整合成同一候选产物，不能只列零散YAML。

## 实盘窗口仍需证明

只使用计算节点/data允许UUID，绝不改系统盘/格式化/接管旧目录；两位测试用户复用受保护POSIX登记。小容量试点先证明真正EDQUOT/inode限制、跨节点本人共享、跨用户和Pod直RPC拒绝、工作区释放保留、NAS同步恢复与失挂载无本地回退，再扩到常用容量。Home仍control临时NAS，外部NAS不加入集群。

实际容量/节点预算、内核quota能力、NFS服务/路由与CSI组件状态尚未现场确认；安装包先提供只读检查和明确阻断，不盲目启用特性、卸载数据盘或修改网络。包验收后统筹给出准确操作范围，再由用户在终端完成需sudo的联合步骤。

本轮无root/SSH/kubectl/真实库/Secret/实际/data/用户workspace/下载/导入/部署，未停止已有工作区或改变Home。无需现在执行旧脚本或sudo。
