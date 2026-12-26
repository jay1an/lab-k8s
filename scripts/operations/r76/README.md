# 在 Nextcloud 打开个人开发盘

[学生操作](../../../docs/STUDENT.md) · [本轮验收](../../../docs/reports/COORDINATOR-R76-REVIEW.md) · [值班手册](../../../docs/operations/RUNBOOK.md)

## 文件到底在哪

| 网盘中的位置 | 工作区路径 | 网盘权限 |
| --- | --- | --- |
| 我的项目 | `~/projects` | 列表、下载、新建目录、创建和更新文件 |
| 训练结果 / 任务编号 | `~/LabRuns/<任务编号>/project/` | 列表、下载 |
| 我的实验文件 | `/exchange` | 原有独立交换卷，仍可改名、移动和删除 |

项目和训练结果使用同一块 Longhorn 个人盘。服务常驻，学生关掉工作区也能下载。正常情况下每人有一个 DAV Pod，CPU 请求 0.1 核、上限 1 核，不占 GPU。停机后这两块卷仍可处于挂载状态。服务没有另建同步目录，也没有改变备份分组。删除工作区不会删除个人盘。

个人目录、项目、任务项目副本是三个不同的范围。[文件服务](../../../deploy/coder-candidate/r50/cloud/internal/exchange/home.go)只提供表内路径。不存在的顶层项目目录显示为空，首次建目录或上传时才创建。路径冲突、所有者不一致或环境标记会阻止访问。隐藏名、常见环境和缓存、符号链接、多硬链接文件不显示，任务的 `console.log` 及依赖目录不在结果路径内。网盘禁止分享这三个挂载，项目文件夹也不能在网盘删除或移动，以免带走页面上看不到的内容。普通代码和 Notebook 内容不做脱敏。

## 日常核查

在 01 的项目根目录执行。`labctl.py doctor` 只读取工作负载的状态、版本和挂载声明，无需登录学生账号。它会将账号的开通状态和磁盘绑定，逐一与当前及历史副本、实际运行的网盘服务核对。

| 账号配置 | 运行中的文件服务应挂载 |
| --- | --- |
| 只开项目 | 仅个人盘 `/personal`，使用独立项目程序 |
| 只开实验盘 | 仅实验盘 `/data`，使用镜像自带的文件服务 |
| 两者都开 | 同时挂载个人盘和实验盘，安装组合版本 |
| 网盘入口已撤销 | 保留原盘，文件服务应退出。保留卷不等于仍有访问权限 |

发布过程中可能短暂不一致，等发布完成后复查。仍报异常时先看是绑定、历史副本还是运行实例不符，保留原盘和备份。巡检只能证明声明和运行状态符合预期，实际读写另用验收账号测试。

其余专项命令依赖控制机本地的发布资料。`views.py verify` 会使用相应授权身份验证两处根目录，不进入学生项目。日常使用 `qa`，当前还支持原有的 `r22a` 和 `r22b`。

```bash
python3 -IBu scripts/operations/labctl.py doctor
python3 -IBu scripts/operations/r71/backend.py verify members-v2
python3 -IBu scripts/operations/r76/cloud_app.py views verify
python3 -IBu scripts/operations/r76/personal_dav.py qa verify
python3 -IBu scripts/operations/r76/views.py qa verify
python3 -IBu scripts/operations/r71/cloud_picker.py verify
```

- [个人盘挂载](personal_dav.py)校验 Coder UUID、命名空间、个人盘声明、Longhorn 卷和既有交换盘。不能根据显示名或目录名认领卷。当前程序由[固定清单](../../../services/lab-runtime/internal/davrelease/release.json)定义，运行时对照初始化程序和内容摘要。仅看旧镜像名不足以判断版本。
- [Nextcloud 目录](views.py)依赖已启用的单用户“我的实验文件”和该用户对应的挂载编号。检查结果应为 HTTP 207。项目可写，结果只读。若同名文件、文件夹或接收的分享占用入口，检查会停止，请由本人处理名称冲突。不要删除或搬走现有内容。
- 入口随门户的交换盘权限显示。单独关闭两个网盘目录后，旧入口仍可能存在，最终访问由 Nextcloud 和文件服务校验。项目目录已在网盘但门户选不到时，核对是否为有效子目录、是否用同一账号登录，再查[选择器](../../../deploy/platform/nextcloud/portal_link/)及[路径换算](../../../web/lab-portal/src/lib/trainingPicker.ts)。

## 逐人启用和撤回

普通工作区开通不自动挂载网盘。本批工具只维护已经核对过身份的三份授权。新增成员先完成交换卷绑定和独立的账号核对，不要复制他人挂载、命名空间或回执。

1. 现网已有 `personal` 控制器和 `lab_exchange_dav` 新版应用。先用 `views.py qa check` 检查原授权及目录，再用 `personal_dav.py qa check` 离线重建并核对预检结果。命令路径均在 `scripts/operations/r76/`。
2. 仅当还在运行旧版 DAV 时执行 `personal_dav.py qa apply`。确认 20 秒无活跃连接后，短时重建该人的文件服务，工作区保持原样。空闲观察无法排除恰好有新上传开始。一次只处理一个账号。
3. 运行 `views.py qa enable`，再执行上节的两项单账号 `verify`。新增挂载未通过验证时会尝试撤回本次新增入口。遇到错误先查实际状态。
4. 只需隐藏新入口时，在原授权还有效时运行 `views.py qa disable`。确认两个目录都返回 404，原有实验盘仍保留。需要卸载个人盘时，再执行 `personal_dav.py qa restore`。撤回不会删除文件。
5. 离组时仍需执行[停写和权限回收](../../../docs/operations/RUNBOOK.md)。已禁用的身份不要为试登录而重新启用。原授权失效或被重建后，目录提供程序不应再采用旧挂载，移除原授权范围也会清除关联设置。核对实际账号状态、挂载和服务退出，不能仅凭页面判断。

## 回退和故障处理

- 单个账号使用上节步骤。若整版回退，先执行 `r71/portal.py check-rollback`，确认目标后才执行 `rollback`。用 `r71/cloud_picker.py restore --step projects` 回到上一版选择器，核对 PHP 缓存更新后再验证 `--step advisees`。路径相对于 `scripts/operations/`。
- 所有人都撤回入口后，才能运行 `r76/cloud_app.py views restore`。控制器降级必须等每个 DAV 恢复到旧版且不再挂个人盘。保留旧版实验盘上传的时间戳修复。
- 停机后额度未退时先核对实际工作负载和控制器。历史 ReplicaSet 即使副本数为 0，也会参与归属检查。只有已恢复旧版服务且需要回退控制器时，才逐人执行 `r76/retire_history.py qa rollback`。脚本核对所属 Deployment、完整模板、期望与实际副本、Pod 引用，并预演删除。确认命中唯一的闲置版本后，原命令加 `--apply`。`failed-pilot` 仅识别本轮早期验收版本。不要手动清除 finalizer。
- 重新检查后，若需要退回 `academic`，顺序为 `r71/backend.py check academic`、`stage academic`、`release academic` 和 `verify academic`。发现任何仍引用个人盘的 DAV 服务、副本或 Pod 时停止降级。回退后本轮巡检的目标版本也需要随发布记录切换。

以上流程不清空 Nextcloud 文件索引、不删除数据卷、不回滚个人数据。使用[专用验收流程](../../review/README.md)验证上传、计算和下载。
