# 后端发布与回退

从仓库根目录操作。[当前清单](../labctl.py)描述代码预期。现场先在 01 核实正在运行的服务，确认目标与现场相邻。每次只更换一个服务或一个开关。

## 先分清三个版本

| 问题 | 使用入口 |
| --- | --- |
| 代码里登记了哪些程序 | `python3 -IB scripts/operations/labctl.py versions` |
| 集群实际运行哪一步 | `python3 -IBu scripts/operations/r71/backend.py verify` |
| 从这一步能到哪里 | `python3 -IB scripts/operations/release_plan.py neighbors <现场步骤>`。省略步骤时读取本地清单末尾 |

`neighbors` 只读本地记录，显示目标服务、程序摘要前缀或配置开关。资源表编号表示该版服务校验的兼容级别。回退不删除列和历史数据。`-web-off` 表示交互工作区的联网开关，不能当作程序回退。

## 新增维护版本

1. 先提交产品源码。选一个未用的 `r数字` 或 `r数字加单个小写字母` 步骤名。每个步骤只选 `lab-policy`、`lab-runtime` 中的一个。
2. 用 `python3 -IB scripts/operations/release_plan.py candidate <步骤> <服务> HEAD` 生成一行，或给出完整的源提交编号。命令在临时目录编译，不修改清单、不发布。核对提交和摘要后在 [backend.csv](backend.csv) 末尾追加。按实际切换次序排列，不能按编号重排或复用旧摘要。
3. 纯程序更新只追加记录。新增兼容条件时，在 [state.py](state.py) 声明能力从哪个服务的哪一步生效。在 [migrations.py](../r71/migrations.py) 明确升级前提、验证和回退约束。[初始状态](initial.py)和[早期固定版本](pins.py)用于识别历史部署。
4. 门户另在 [versions.py](../r71/versions.py) 维护源提交、清单摘要、上一个线上版本。更新[当前状态](../../../docs/STATUS.md)及报告前先核对实际验收结果。完整报告的末节由 `labctl.py versions --markdown` 生成。
5. 提交候选。在有完整历史的仓库运行 `python3 -IBu scripts/review/service_builds.py`。按[本地检查](../../review/README.md)运行 `--committed --only ops policy runtime --race`，同步改门户时加 `portal http` 与 `--browser`。校验顺序和反向操作的用例见[发布路径测试](../../review/r71/test_release_graph.py)。

## 变更现场

[值班手册](../../../docs/operations/RUNBOOK.md)列出备份、额度与缓存检查。核对正在操作的账号、存储和训练。等待已派发任务完成，禁止代替学生取消训练。使用 [backend.py](../r71/backend.py)，每次都带同一个目标步骤。

| 动作 | 通过后再继续 |
| --- | --- |
| `check` | 验证前置条件、构建与服务端预演，核对将变更的服务 |
| `stage` | 准备程序或必要的资源，继续保留现用版本 |
| `release` | 取得[发布锁和调度保护](../README.md#训练服务切换)，切换服务并检查新实例 |
| `verify` | 复核运行组合、接口、磁盘和额度。再检查 `labctl.py doctor` |

后端通过后再使用 [portal.py](../r71/portal.py) 的 `build`、`check`、`release` 和 `verify`。失败时先用 `verify` 确认实际位置。涉及门户兼容性时先用 `check-rollback`、`rollback` 恢复入口，再按相邻目标逐步执行后端的四个动作。遇到配置漂移或有任务在运行时停止切换，保留已有构建、回执和用户数据。
