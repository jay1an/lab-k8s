# 学生使用与扩容评估

2026 年 12 月 29 日晚，UTC+8。基线为集成分支 `3b68b077` 和 [R256 现网](COORDINATOR-R256-REVIEW.md)。本轮只读检查现网，使用模拟文件复现学生操作。没有改配置、启动 GPU 任务或读取学生文件。

**先修选项目，再补停机时的磁盘余量。** 接收正式论文前，另用测试材料走完审核、归档和恢复流程。暂时无需增加常驻服务或改 NAS。

## 一、从网盘提交 GPU 任务

**当前可用的做法**　把单个脚本放进文件夹。多层项目先选整个项目，例如 `demo`，再填 `python src/fit.py`。换项目时重新核对命令、依赖选项和只读数据路径。

用 [Nextcloud 目录服务](../../deploy/platform/nextcloud/portal_link/lib/Service/ExperimentFolders.php) 生成模拟目录，Chromium 在 1366 和 390 像素宽度下操作[选择器](../../deploy/platform/nextcloud/portal_link/js/r71/picker.js)与[任务表单](../../web/lab-portal/src/components/TrainingFiles.tsx)。两档返回相同。另用完整门户和模拟提交接口核对请求，调用实际 [CPU 准备程序](../../services/lab-runtime/internal/training/runner.py)复制项目并校验，用本地 Python 运行自写样例。

| 操作 | 复现结果 | 修复后应满足 |
| --- | --- | --- |
| 在“我的实验文件”根目录只放 `train.py` | 选择器提示先上传文件夹。在 `flat` 下放入同名脚本后可选。在“我的项目”中对照测试，`flat/train.py` 可运行 | 支持单独选择脚本，只带选中的文件，禁止把整块盘当成项目 |
| 项目有 `demo/src/fit.py`、`demo/configs/model.txt` 和 `demo/requirements.txt`。进入 `src` 点击“使用脚本” | 副本只有 `fit.py`，语法检查通过，运行时找不到 `configs/model.txt`。选 `demo` 再填相对入口就能读到配置 | 选定项目根目录后，在其下选入口时保持根目录。让学生能看见实际运行目录 |
| 首次选择只含 `fit.py` 和 `run.py` 的文件夹，或从另一个项目切到它 | 首次仍提交 `train.py`。切换后可带上旧的 `src/fit.py --epochs 3` 及安装依赖选项。准备阶段依次可复现 `script_missing` 和纠正入口后的 `requirements_missing` | 无法确定入口时先选脚本。重新核对依赖和参数，在表单内解决可确定的冲突，保留用户手填内容供复用 |
| 先选项目内 `apple/data`，再换到 `pear` | 完整路径随表单更新，模拟提交指向 `pear/data`。两个目录都存在时，CPU 准备通过。换盘时数据来源也会随项目改变 | 原来明确选过的数据路径发生变化时，提交前请学生确认或重选 |
| 命令只填了 `python `，再去网盘选有效脚本 | 窗口关闭，原项目未更新。返回页先确认收到，原页后解析命令并报错 | 允许重新选入口修正残缺命令。只有表单接收选择后才显示成功 |

维护入口在[选择结果处理](../../web/lab-portal/src/lib/trainingPicker.ts)、[已有表单测试](../../web/lab-portal/src/tests/r71-folders.test.tsx)和[只读挂载](../../services/lab-runtime/internal/training/job.go)。切换数据的测试止于提交请求和 CPU 准备，未挂载实际的 `/input`。保留 CPU 检查、个人盘边界及只读数据规则。

过去 14 天汇总含验收任务，共 40 次，30 次成功、6 次取消、3 次失败、1 次超时。记录中有一次入口不存在，无法据此认定由本次复现的问题引发。

## 二、工作区关机时查看磁盘余量

[个人盘位置](../../scripts/operations/lab_health/home_receipts.sql)与[文件用量](../../services/lab-policy/internal/httpapi/disk_usage.go)独立。6 块就绪个人盘位置都在更新。检查时门户数据库中 3 块没有用量样本，3 块的样本超过两分钟。打开页面时，运行中的工作区可以补采。停止的工作区被跳过。[个人磁盘页](../../web/lab-portal/src/pages/StoragePage.tsx)对实验盘展示的是分配容量。

22:39 和 22:40 两次只读核对。按运行实例 UID、节点、命名空间、挂载名和卷声明匹配现有文件服务与节点统计，前后核对挂载未变化。两次都有 3 块个人盘、3 块实验盘提供两分钟内的文件系统容量、可用字节和文件索引余量。其中两块个人盘没有运行中的交互工作区。

建议复用[节点采样](../../scripts/operations/r75/traffic.py)和[挂载核对](../../scripts/operations/lab_health/dav_runtime.py)，按本人和当前卷标识核验、去重。对已有挂载展示可用空间，文件索引快耗尽时再提醒。无挂载时保留采样时间或显示未知，无需为取数启动工作区。验收包括停机后网盘上传、同一盘重复挂载、旧卷替换、权限撤回和样本过期。NAS 继续只提供存储。

## 三、论文归档怎样交给老师验收

01 的[接收器](../operations/RUNBOOK.md#01-归档接收器更新)仍为 v1.0.0，兼容合格材料。临时目录已验证接收、重复投递、回执、校验和 ZIP 内容。新版增强异常清单回报，尚未部署。最近两次正式定时审计均为 0 批。该数字只统计归档批次，无法推断有多少草稿或待审论文。

1. 在隔离环境用带子目录的正文、数据和代码，由学生提交，导师退回一次，学生改完再送审。核对通过后无法原地修改，另一个学生无法查看。故意缺一份文件时不得显示归档成功。
2. 核对按年入库、版本、回执和导出 ZIP。首次真实归档且完成下一次日备后，在独立目录恢复该版本，逐件比对大小和摘要。测试材料留在隔离环境，不占正式编号。
3. [网盘日备](../../scripts/operations/control02/cloud_daily.py)的目录范围覆盖[论文数据和归档清单](../../scripts/operations/control02/paper_v2_runtime.py)。同一 NAS 上的日备可验证能否恢复，不能据此标记为[独立备份已验证](../../deploy/platform/nextcloud/paper_archive/README.md#independent-backup-adapter)。

## 四、扩招与维护

| 何时 | 建议 | 依据 |
| --- | --- | --- |
| 下一批学生入组前 | 管理员先预览整批账号占用，按计算节点核对余量，再逐个开通 | [当前检查](../../scripts/operations/r71/readiness.py)验证至少放得下一块 50 GiB 个人盘。按同一算法，两节点分别约有 929、601 GiB。假设 20 人都用 50 GiB 单副本个人盘和 10 GiB 双副本实验盘，共需调度 1,400 GiB。实际还要看每台机器的分布和预留 |
| 扩大网盘服务时 | 把共用程序放进固定版本镜像。账户、凭据与卷继续单独隔离 | [程序缓存估算](../../scripts/operations/lab_health/dav_cache.py)含中心共 103 MiB，每新增一份上界为 3 MiB。新增 30 份达到 193 MiB，超过 192 MiB 复核线。这条线用于提醒复查，不限制账号数 |
| 日常使用 | GPU 任务结束后，下次登录仍能看见一次提醒，点击直达结果或错误。论文待办留在网盘 | 现有[浏览器提醒](../../web/lab-portal/src/components/TaskAlerts.tsx)依赖原标签页。无需邮箱，也不用在首页加说明区 |
| 对外承诺校外可用前 | 用独立校外设备验证登录、终端、VS Code、Jupyter 和网盘上传 | [校外接入](../operations/STUDENT-ACCESS.md)尚缺客户端实测。内网巡检无法覆盖这条路径 |
| 学生接手维护前 | 对齐线上版本和默认分支，按发布流程复验后再合并 | 评估基线比 `origin/main` 多 285 个提交。当前维护按[贡献指南](../../CONTRIBUTING.md)使用集成分支 |
| 2027 年 3 月前 | 给个人网盘证书安排维护窗口 | 3 份证书最早 2027 年 3 月 20 日 UTC 到期，目前有到期提醒，[续期](R84-OPERATIONS.md)仍需人工操作 |

## 只读复查

在 01 的项目目录用[巡检工具](../../scripts/operations/README.md)执行。系统 70 项、入口 12 项、网盘 2 项、控制面 21 项均通过。22:26 至 22:29 采样 182 秒，4,524 次控制面请求中 5xx 与 429 均为 0。4 台节点就绪，10 块学生卷均有近期备份。该采样只代表此时段。

```bash
python3 -IBu scripts/operations/labctl.py doctor
python3 -IBu scripts/operations/labctl.py access
python3 -IBu scripts/operations/labctl.py dav
python3 -IBu scripts/operations/labctl.py control --sample 182 --disk --student-cache
python3 -IBu scripts/operations/paper_receiver.py check
```
