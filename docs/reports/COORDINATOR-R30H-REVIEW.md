# R30H 安装包验收：仅原 W3 修实际安装路径与权限

2026-12-01，新加坡时间。W3 5ad3c6a/c68d004/19b18bc/9d308af 源码与报告已读。
尚未合入其产品、导入镜像、安装服务、执行 migration0026 或启停用户工作区；现网仍 R29。

## Git 跟踪核实与用户新要求

- origin 为 https://github.com/jay1an/lab-k8s.git，远端默认分支 main。
- git ls-remote 核实远端 main=b5d76d1，与本轮开始的中央 HEAD 一致；本地仍沿用
  integration/review-round6-closeout，不擅自切换/强制更新其他分支。
- Policy/Runtime/Resources/Storage、Portal、deploy/contracts/scripts/docs 均有 Git 跟踪；
  本轮开始这些目录没有未跟踪代码。W3 新操作包已提交在原 worker 分支，尚未合入中央，
  远端未发现该 worker 分支。
- .kube、.ssh、target、node_modules、dist 在指定目录的 tracked 数为0，已检查的构建/私有路径
  被 ignore；未读取其中凭据内容，也没有进行全库扫描或修改忽略规则。
- 用户要求以后变更顺带提交：每轮验收/实现所产生的相关改动做明确范围的 Git commit，
  区分本地提交、远端推送与实际部署。未通过的 worker 产品不因提交要求而直接合流。

## 原检查与新复现

W3 三个自执行测试脚本逐一运行均通过：render_targets、installer、release。
这些文件通过main()执行，unittest discover不会运行它们，不能把“0 tests”当通过。

新增独立 `scripts/review/r30h-installer-probes.py` 使用实际 prepare-storage-r30/observer-source
的副本，在自有临时根中调用安装器，无sudo/systemctl/真实输入。6项均复现失败：

| 检查 | 实际问题 |
| --- | --- |
| current链接解析 | 指到 `<root>/<ref>`，实际代码在 `<root>/releases/<ref>` |
| DynamicUser读取登记文件 | registry直传root私有路径，未走credential，目录0750/文件0600不可读 |
| DynamicUser读取代码 | 复制实际制品后两个模块目录仍0700，非root无法导入 |
| 配置冲突保留当前版本 | 新ref已切current后才拒绝不一致的policy-token |
| 缺模块拒绝 | 仅检查observe_once.py，缺lab_storage/observe.py仍接受计划 |
| 开机启用 | 两unit缺[Install]/WantedBy，enable不能建立常规开机启动关系 |

证据 target/review-r30h/installer-boundaries.log。NFS固定设备/dev/sda1与当前只读findmnt一致；
不把这个已匹配项当额外阻塞。额外小修：StartLimitIntervalSec应在[Unit]，不要放[Service]。

## 后续

只原W3按 R30J-W3-install-boundaries.md 修，不重建镜像、不改采集/Policy/Portal功能。
W1/W2/W4本轮功能已过，W5无新任务；不新worker/自动消息，不执行任何现场写入。
原 prepare-storage-r30 两镜像、冻结产品a3e2994和实际数据保持。
