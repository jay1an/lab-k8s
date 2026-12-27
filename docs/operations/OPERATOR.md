# 接手账号服务

日常建号、重置密码和办理毕业都在[用户与额度](https://coder.lab.apple1ab.site/lab/admin/users)。只有轮值维护人员需要在 01 接手后台程序。调试功能时先用[本地验证](../../scripts/review/README.md)，无需访问生产密钥、数据库或网盘。

## 先做离线演练

准备好 Go、Python、Node 和测试程序并保留 Git 历史。第一条验证当前提交，在临时目录运行单元测试、隔离的 Keycloak、Coder 和 Policy。第二条重建[版本清单](../../scripts/operations/r71/versions.py)中指定的账号服务和两个网盘程序，核对发布摘要后才在空的用户目录里自检。两次检查都不访问集群。测试完成后清除临时凭据。

```bash
python3 -IBu scripts/review/check.py --committed --only docs ops accounts
python3 -IBu scripts/review/r79/package.py --pinned
```

改动后台后，去掉 `--pinned` 测试已提交的开发版。尚未提交的文件不会打进包。开发版可以与发布版不同，不能用开发版的摘要替换发布凭据。若提示历史不全，先核对集成分支、是否为浅克隆以及文件服务对应的两个源提交。确认现场实际安装状态还要执行下方的 01 检查。

能解释下面三件事就可以开始跟进账号问题。

| 现象 | 核对位置 |
| --- | --- |
| 保存了权限，为什么还在等待 | [Policy 的学生任务](../../services/lab-policy/internal/store/student_jobs.go)记录请求版本、租约和结果。[执行顺序](../../scripts/operations/r79/worker.py)还会核对首次登录、个人盘、网盘身份和正在运行的资源。 |
| 中途重试会不会换盘 | [实验盘](../../scripts/operations/r79/student_disks.py)按 Coder 身份、存储编号、代次和卷标识核对。已有卷的回执优先。撤权只撤访问入口，磁盘继续保留。 |
| 如何确认停用生效 | [身份核对](../../scripts/operations/r79/student_identity.py)使用独立的只读凭据。需要停用时短暂启动仅监听本机的 Coder，退出后再从主实例核对结果。还要检查网盘入口、训练授权和卷保留结果。 |

## 在 01 核对现有部署

使用已授权的非 root 运维账号和当班记录中的项目目录。先执行只读检查。

```bash
python3 -IB scripts/operations/operator_site.py
python3 -IB scripts/operations/r79/consumer.py verify
python3 -IB scripts/operations/reader_release.py
python3 -IB scripts/operations/labctl.py doctor
```

- [本机配置](../../scripts/operations/operator_site.py)在 `~/.config/lab-platform/operator.json`，只记录运维用户、主机、集群、代码和资产位置。配置目录权限为 700，文件为 600。核对运行用户、路径、文件属主、主机、集群上下文和程序摘要。工作区与冻结包使用同一份配置。
- `target/r79-operator/` 是账号服务的私有状态，包含授权回执、卷绑定、挂载凭据和不可变版本包。交接时保留，禁止上传到 Git 或工单。另一份代码副本没有这些资料，不能代替原部署。
- 巡检同时核对账号后台的定时任务、安装包版本和控制器兼容回执。`consumer.py verify` 还会校验安装包内的文件和代码、控制器当前副本、两种文件服务的配置与初始化镜像。`controller-approvals/` 位于上述私有目录中。每份回执只对一个已登记的 Runtime 摘要和对应的四份配置有效。更新和回退步骤见[账号维护](../../scripts/operations/r79/README.md#升级与回退)。

需要更换运维账号或目录时，先完成运维权限、现有状态和密钥的受控移交，核对原服务已停止领取新请求，不要同时运行两份。首次登记在新目录运行 `python3 -IB scripts/operations/operator_site.py --bind --credentials "$OWNER_DIRECTORY" --binary "$CODER_BINARY"`。变量分别为原 Coder 管理资料目录和经过核验的程序绝对路径。此命令不创建账号、不拷贝文件、不替换不同的本机配置。再次执行上面四项核对。进程入口变化时还要按原部署记录核对服务实际位置。

## 读取凭据和续期

工作区页面依靠 Coder 只读凭据。现有程序每小时第 53 分检查，剩余 48 小时内续期。`reader_release.py` 先核对既有时间表，再以只读方式验证候选包。更新程序使用 `--apply`，不改时间表。现有程序与首版不同时用 `--previous` 提供核实过的旧摘要。保留 `~/.local/state/lab-coder-read/check.before-<旧摘要>` 和对应版本的依赖。

| 检查结果 | 操作 |
| --- | --- |
| `skip` 且工作区读取 200 | 记录有效期即可，无需手工签发。 |
| 存在 `pending` | 检查 Policy 发布和读取状态。下一次检查会核对已安装凭据，继续未完成的发布。不要手工清除标记。 |
| `maintenance-logout-failed.json` | 暂停新的维护登录，确认相应会话已经退出再处理。保留故障证据，不发送密码或会话内容。 |
| 新版运行异常 | 先确认没有续期或发布进行。核对原文件摘要和旧版依赖，在同一目录用原属主和 700 权限原子替换 `check.py`。回退程序不会撤销已生效的凭据。复查原有时间表、有效期和工作区读取。 |
