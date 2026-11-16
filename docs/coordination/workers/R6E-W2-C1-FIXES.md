# 原W2，C1只修离线顺序、完整绑定证据与新脚本清理

131e701已通过C1验收，三组修订均关闭。当前转入[C2权限对照](R6E-W2-C2-scopes.md)，
本页仅保留历史，不重做已通过C1。

继续现分支`worker/w2-round6-auth-evidence`，当前`384ab9f`，保全工作树，不新worker/分支。
先读统筹`docs/reports/COORDINATOR-R6E-C1.md`。原13项和独立八组全量数据保持已经成立；
不重做架构或扩展C2，本次只关闭下面三组原C1缺口。A/B仍关闭不返工。

## 1. 整个旧email映射窗口保持离线

从停止自己Coder并wait，到drop旧兼容约束、构造空email、元数据映射、冲突事务回滚、
恢复并验证官方约束，期间不得启动Coder。删除当前为了401探测而提前重启的步骤，
用离线SQL确认旧email状态即可，不需要让缺约束的新官方Coder处理请求。
最后才重启同一库，真实旧五位密码登录仍原UUID，再继续已跑通的官方转换/新OIDC会话。
记录停机窗口阶段和本次存活Coder数量，恢复约束检查含正确表和validated状态。

## 2. 保存并比较完整的迁移前/后关联数据

当前两条workspace_bindings.home_claim为空，baseline.json没保存Policy/B数据。
在迁移前按契约填非空home_claim、owner_label，并与真实A/B workspace/build/template关联。
现有函数在`services/lab-policy/internal/model/entities.go`：
namespace=`coder-u-<完整UUID>`；owner_label=UUID；home_claim=`home-<去横线UUID>`。
Home.volume_name保持现有合法值，别把PVC claim名和volume名混为一谈；不创建真实K8s/NFS。

将A/B UUID、workspace/build/template/version/参数以及Policy subject/Home/binding/reservation
完整必要字段写到私有baseline和after文件，包含namespace、home_claim、UID/GID/project/volume/
hard_limit等；不能只存部分值或在转换后才建立Home。可比较完整规范化行避免漏字段，
同时用新A会话读取原workspace/build/参数核对latest build/template_version等实际关联。
每个大小写冲突用例单独验证唯一性错误（不是捕获任意异常就算成功），并比较A/B事务前后无半更新。
合成旧hash只验证映射前后未变，不将它写入报告；OIDC后凭据变化遵循官方语义。

## 3. 保留A的私有输出和清理失败非零语义

keycloak.log目前直接open，实测0664；按A规范创建为0600，保持目录0700、独立config/cache。
新auth5_migration.main必须消费cleanup_databases的失败结果，不能try先return0、finally只打印
清理失败后仍退出0。可采用run/main分层或统一收尾，但保留原错误、不让finally覆盖真实异常。
给这个新入口一条DROP失败非零用例（复用A的状态/故障注入即可），不要只引用A.main旧测试。
只收自己成功创建的库/进程，保持kill后wait，不让统筹兜底清理掩盖测试失败。

## 验收与交付

修后跑新C1完整流程及上述必要回归，更新原`docs/reports/W2-R6E-C1.md`和AUTH5-EVALUATION。
准确记录source_ref、命令、完整before/after、真实通过/失败和模拟边界。
参考统筹`scripts/review/r6ec1-migration-review.py`，不修改统筹QA来凑绿；不用重复Go/Portal/
workspace全套或A清理全套，保持B checked opener，不复活plain路径。
环境/模板/固定工具均沿原C1提示词，已实际运行，无新下载/真实模板/权限前置。
只提交源码/测试/报告，不提交数据库、运行日志、凭据或依赖包。C2仍留下一批。
root、集群写/server dry-run、真实库/账号/已有Keycloak、宿主socket/NFS/配额、网关/DNS/TLS、
镜像导入/部署切流不做；4190与旧平台保留。统筹只指导/合成/验收，实现由你完成。
