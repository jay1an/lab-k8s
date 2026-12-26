# R83　学生第一次 GPU 训练

已完成源码、隔离数据库和浏览器检查。现场版本以[当前状态](../STATUS.md)为准。本轮没有在生产环境提交训练。

## 学生操作

- [示例入口](https://coder.lab.apple1ab.site/lab/training/new?example=linear)允许预览和下载单卡或双卡代码。确认提交后才排队。最长运行 5 分钟。原项目草稿在同一标签页中保留，切换示例时不发送原项目路径和参数。
- 示例和普通项目均经过本人个人盘、额度、同机资源、撤销和回收检查。只在 CPU 准备阶段写本次任务目录。示例不需要网盘、实验盘或公共库。结果从个人盘进入；有网盘项目权限的学生可直达本次结果。
- 准备节点先检查入口脚本。空文件、语法错误、准备期间被替换的脚本不会被调度到显卡。检查进程使用训练解释器，忽略用户路径，不加载项目模块，不打印源码。运行时仍核对副本摘要。
- 依赖支持包名、固定版本和版本范围。使用受管源的 wheel。已安装且满足约束的库沿用训练镜像版本，直接和间接依赖均不得替换内置训练框架。CPU 预检不保证学生代码运行时没有错误。

## 验证与维护

[用法](../STUDENT.md) · [请求约束](../../contracts/training-hardware.md) · [训练执行器](../../services/lab-runtime/internal/training/runner.py) · [示例源码](../../services/lab-runtime/internal/training/examples/) · [门户入口](../../web/lab-portal/src/components/TrainingExample.tsx)

```bash
python3 -IBu scripts/review/check.py --only policy runtime http --race
python3 -IBu scripts/review/check.py --only docs portal --browser
```

- Runtime 和 Policy 竞态测试通过，训练执行器 20 项通过。临时 PostgreSQL 复测了单卡账号双卡拒绝、等候、分配、取消和确认回收。修正无公共卷时向非空字段写入空值的问题。
- 门户 453 项通过。使用生产构建和模拟账号的五项 Chromium 流程通过，包括[示例到结果的浏览器验收](../../scripts/review/r83/training.cjs)。1360 浅色、390 深色。示例任务响应来自本地测试，验证结果链接指向本人任务，未访问真实云盘或显卡。
- 文档验证 20 份当前指南及 469 个相对引用。已提交的 `train.py`、`train_ddp.py` 移到 Runtime，门户直接打包相同文件，旧版下载核对仍使用原提交。
- Runtime 按当前版本重建训练 Pod 进行校验。更新包含训练执行器的版本时，要先确认没有活动训练 Job 和 Pod，并在受控窗口切换。先准备 Runtime 和 Policy，再开放门户入口。回退前也应确认没有活动示例任务。
